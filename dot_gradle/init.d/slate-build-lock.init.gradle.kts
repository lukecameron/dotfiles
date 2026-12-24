// Limits the slate Gradle builds on this machine, however they were started: a Claude Bash call, a
// script, a subagent, a terminal, IntelliJ, or a worktree of any age. Gradle runs every init script in
// ~/.gradle/init.d for every build, so nothing has to route a build through a wrapper.
//
// There are two areas, each with its own slots and its own queue in ~/.gradle:
//   building             slate-build.lock, slate-build-2.lock (2 at most)  slate-build-queue
//   integration testing  slate-integration-1.lock and up (6 at most)       slate-integration-queue
// Everything a build does counts as building, except running integration tests: they take minutes of
// wall time and little CPU, so they would keep others from compiling. The root project's "test" without
// --tests runs them too, so it counts as integration testing. The number of integration slots is one per
// 16 GB of memory, from 1 to 6.
//
// A build gives up its slot in one area before it waits for the other, and never holds both, so builds
// cannot deadlock. With --parallel, its integration tests and its other tasks take turns.
//
// The slate repo carries the same code, with at most 4 integration slots, in
// services/slate-api-core/gradle/build-lock.settings.gradle.kts. This copy covers worktrees from before
// that file. A build that loads both runs only one of them, because both register the build service under
// one name. Change them together.
//
// Each slot is an OS file lock held by the Gradle daemon running the build. Gradle closes the build
// service at the end of every build, passed, failed or cancelled, and the OS drops the lock if the daemon
// dies, so a dead build never keeps a slot. A waiting build waits without a time limit and prints who
// holds the slots; the lock files name their holders too (a daemon that was killed leaves its text behind,
// but not its lock).
//
// Waiting builds take slots in arrival order: each writes a ticket named by its arrival time into the
// queue folder and takes a slot only when no live ticket is older.
//
// Earlier versions lock the whole of slate-build.lock; this one locks only the last byte, which a
// whole-file lock covers, because Windows refuses reads of a locked range and the holder's name has to
// stay readable. An earlier version keeps its build slot through its integration tests.
//
// Dev servers (bootRun, bootTestRun, IntelliJ's ".main()" runs) and evalRun, which waits on LLM calls, give
// up the build slot when they start. --continuous builds wait for a build slot and then hold nothing.
//
// A build whose requested tasks all start with "spotless" takes no slot: it only formats or checks formatting.
// It still registers the build service, so that a worktree's older copy of this code does not take one for it.
//
// Each build slot has its own Kotlin daemon, through a run-files folder in ~/.gradle/slate-kotlin. One full
// test compile nearly fills a Kotlin daemon's 8 GB heap, so two in one daemon stall in garbage collection.
// The folder name includes a hash of kotlin.daemon.jvmargs, because Kotlin reuses a daemon with another
// garbage collector. An idle one exits after 15 minutes. A developer's own kotlin.daemon.options are added
// after these. Kotlin splits that property at commas, so a Gradle home with a comma in its path keeps the
// shared daemon. Compiling takes about 12 GB a slot, so there is one build slot per 32 GB of memory, from 1
// to 2. The code divides by 30 and 15 because Linux and Windows report less memory than is installed.
//
// A nested or included build runs inside its outer build's slot. It must not even open the slot files: on
// macOS and Linux, closing any handle on a file drops every lock the process holds on it.
//
// If the files cannot be written or locked, the build warns and carries on without a slot.
//
// Slate does not use Gradle's configuration cache, which rejects the beforeTask and afterTask hooks.

import com.sun.management.OperatingSystemMXBean
import org.gradle.api.internal.tasks.testing.filter.DefaultTestFilter
import org.gradle.api.services.BuildService
import org.gradle.api.services.BuildServiceParameters
import java.io.IOException
import java.lang.management.ManagementFactory
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.StandardOpenOption.CREATE
import java.nio.file.StandardOpenOption.READ
import java.nio.file.StandardOpenOption.WRITE
import java.time.LocalDateTime
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

abstract class SlateBuildLock :
    BuildService<SlateBuildLock.Params>,
    AutoCloseable {
    interface Params : BuildServiceParameters {
        val gradleUserHome: Property<String>
        val build: Property<String>
        val kotlinDaemonJvmArgs: Property<String>
        val buildSlots: Property<Int>
        val integrationSlots: Property<Int>
    }

    private class Area(
        val slotName: String,
        val slotFiles: List<File>,
        val queue: File,
    )

    private class Slot(
        val file: File,
        val lock: FileChannel,
    )

    private val logger = Logging.getLogger(SlateBuildLock::class.java)
    private val home = File(parameters.gradleUserHome.get())
    private val building =
        Area(
            slotName = "slate build slot",
            slotFiles = listOf("slate-build.lock", "slate-build-2.lock").take(parameters.buildSlots.get()).map { File(home, it) },
            queue = File(home, "slate-build-queue"),
        )
    private val integrationTesting =
        Area(
            slotName = "slate integration test slot",
            slotFiles = (1..parameters.integrationSlots.get()).map { File(home, "slate-integration-$it.lock") },
            queue = File(home, "slate-integration-queue"),
        )

    private val ownKotlinDaemonOptions: String? = System.getProperty(KOTLIN_DAEMON_OPTIONS)
    private val monitor = ReentrantLock()
    private val taskFinished = monitor.newCondition()
    private var runningTasks = 0
    private var area: Area? = null
    private var slot: Slot? = null

    init {
        moveTo(building)
    }

    fun taskStarting(task: Task) =
        monitor.withLock {
            val needed = areaOf(task)
            while (runningTasks > 0 && area !== needed) taskFinished.await()
            if (area !== needed) moveTo(needed)
            if (needed != null) runningTasks++
        }

    fun taskFinished(task: Task) =
        monitor.withLock {
            if (areaOf(task) != null) runningTasks--
            taskFinished.signalAll()
        }

    private fun areaOf(task: Task): Area? =
        when {
            task.name in tasksWithoutSlot || task.name.endsWith(".main()") -> null
            task.name in integrationTestTasks || isWholeTestSuite(task) -> integrationTesting
            else -> building
        }

    private fun isWholeTestSuite(task: Task) =
        task.path == ":test" && task is Test && (task.filter as DefaultTestFilter).commandLineIncludePatterns.isEmpty()

    private fun moveTo(next: Area?) {
        close()
        if (next == null) return
        try {
            slot = waitForSlot(next).also { if (next === building) useKotlinDaemonOf(it) }
        } catch (e: IOException) {
            logger.warn("Carrying on without a ${next.slotName}: $e")
        }
        area = next
    }

    private fun waitForSlot(area: Area): Slot {
        area.queue.mkdirs()
        val ticket = File(area.queue, "%020d-%d".format(System.currentTimeMillis(), ProcessHandle.current().pid()))
        val holder = "${parameters.build.get()}, since ${LocalDateTime.now().withNano(0)}\n"
        ticket.writeText(holder)
        try {
            val started = System.nanoTime()
            var shownPlace = 0
            while (true) {
                if (!ticket.setLastModified(System.currentTimeMillis())) ticket.writeText(holder)
                val place = liveTickets(area.queue).count { it.name < ticket.name } + 1
                val taken = if (place == 1) area.slotFiles.firstNotNullOfOrNull { tryTake(it, holder) } else null
                if (taken != null) {
                    if (shownPlace > 0) logger.quiet("Got a ${area.slotName} after ${(System.nanoTime() - started) / 1_000_000_000}s")
                    return taken
                }
                if (place != shownPlace) {
                    shownPlace = place
                    logger.quiet("Waiting for a ${area.slotName}, number $place in the queue. Running: ${holders(area)}")
                }
                Thread.sleep(1000)
            }
        } finally {
            ticket.delete()
        }
    }

    private fun useKotlinDaemonOf(slot: Slot) {
        val settings = Integer.toHexString(parameters.kotlinDaemonJvmArgs.get().hashCode())
        val runFiles = File(home, "slate-kotlin/${slot.file.nameWithoutExtension}-$settings").apply { mkdirs() }
        if (',' in runFiles.path) return
        val slotOptions = "runFilesPath=$runFiles,autoshutdownIdleSeconds=$KOTLIN_DAEMON_IDLE_SECONDS"
        val ownOptions = ownKotlinDaemonOptions?.trim('"', '\'')
        System.setProperty(KOTLIN_DAEMON_OPTIONS, listOfNotNull(slotOptions, ownOptions).joinToString(","))
    }

    private fun tryTake(
        slotFile: File,
        holder: String,
    ): Slot? {
        val opened = FileChannel.open(slotFile.toPath(), CREATE, READ, WRITE)
        try {
            if (opened.tryLock(Long.MAX_VALUE - 1, 1, false) != null) {
                opened.truncate(0)
                opened.write(ByteBuffer.wrap(holder.toByteArray()), 0)
                return Slot(slotFile, opened)
            }
        } catch (e: Throwable) {
            opened.close()
            throw e
        }
        opened.close()
        return null
    }

    private fun holders(area: Area): String =
        area.slotFiles
            .map { file -> runCatching { file.readText().trim() }.getOrDefault("") }
            .filter { it.isNotEmpty() }
            .joinToString("; ")
            .ifEmpty { "other builds" }

    private fun liveTickets(queue: File): List<File> =
        queue.listFiles().orEmpty().filter { ticket ->
            val waiter = ticket.name.substringAfter('-').toLongOrNull()
            val waiterRuns = waiter != null && ProcessHandle.of(waiter).isPresent
            val touchedLately = System.currentTimeMillis() - ticket.lastModified() < 60_000
            (waiterRuns && touchedLately).also { if (!it) ticket.delete() }
        }

    override fun close() {
        slot?.lock?.use { it.truncate(0) }
        slot = null
        area = null
        if (ownKotlinDaemonOptions == null) {
            System.clearProperty(KOTLIN_DAEMON_OPTIONS)
        } else {
            System.setProperty(KOTLIN_DAEMON_OPTIONS, ownKotlinDaemonOptions)
        }
    }

    private companion object {
        const val KOTLIN_DAEMON_OPTIONS = "kotlin.daemon.options"
        const val KOTLIN_DAEMON_IDLE_SECONDS = 900
        val integrationTestTasks = setOf("integrationTest", "acceptanceTest", "latchTwinEvalExemplars")
        val tasksWithoutSlot = setOf("bootRun", "bootTestRun", "evalRun")
    }
}

val gigabytesPerBuildSlot = 30
val maxBuildSlots = 2
val gigabytesPerIntegrationSlot = 15
val maxIntegrationSlots = 6

gradle.settingsEvaluated {
    val isNested = gradle.parent != null
    val isCi = System.getenv("GITHUB_ACTIONS") == "true"
    val isAlreadyLocked = gradle.sharedServices.registrations.findByName("slateBuildLock") != null
    if (rootProject.name != "slate-api-core" || isNested || isCi || isAlreadyLocked) return@settingsEvaluated
    val memoryGigabytes = (ManagementFactory.getOperatingSystemMXBean() as OperatingSystemMXBean).totalMemorySize shr 30

    fun slotsFor(
        gigabytesPerSlot: Int,
        maxSlots: Int,
    ) = (memoryGigabytes / gigabytesPerSlot).toInt().coerceIn(1, maxSlots)
    val lockService =
        gradle.sharedServices
            .registerIfAbsent("slateBuildLock", SlateBuildLock::class.java) {
                parameters.gradleUserHome.set(gradle.gradleUserHomeDir.path)
                parameters.build.set(
                    "Gradle daemon pid ${ProcessHandle.current().pid()} in $rootDir, tasks ${gradle.startParameter.taskNames}",
                )
                parameters.kotlinDaemonJvmArgs.set(providers.gradleProperty("kotlin.daemon.jvmargs").orElse(""))
                parameters.buildSlots.set(slotsFor(gigabytesPerBuildSlot, maxBuildSlots))
                parameters.integrationSlots.set(slotsFor(gigabytesPerIntegrationSlot, maxIntegrationSlots))
            }
    val requestedTasks = gradle.startParameter.taskNames
    val onlyFormats = requestedTasks.isNotEmpty() && requestedTasks.all { it.substringAfterLast(':').startsWith("spotless") }
    if (onlyFormats) return@settingsEvaluated
    val lock = lockService.get()
    gradle.taskGraph.whenReady {
        if (gradle.startParameter.isContinuous) {
            lock.close()
        } else {
            @Suppress("DEPRECATION")
            beforeTask {
                if (actions.isNotEmpty()) lock.taskStarting(this)
            }
            @Suppress("DEPRECATION")
            afterTask {
                if (actions.isNotEmpty()) lock.taskFinished(this)
            }
        }
    }
}
