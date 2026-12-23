package io.github.compiledyet.politicianstattracker

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.sample
import kotlinx.coroutines.launch

/** Keeps the app alive while a long download runs, and shows its progress. */
class DownloadService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val downloads get() = (application as App).downloads
    private var job: String? = null
    private var awake: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val name = intent?.getStringExtra(JOB)
        if (intent?.action == STOP) {
            name?.let(downloads::stop)
            if (job == null) stopSelf()
            return START_NOT_STICKY
        }
        // Android requires this for every start, even one that turns out to be needless.
        ServiceCompat.startForeground(
            this, NOTIFICATION, notification(name, "Starting"),
            if (android.os.Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            else 0,
        )
        if (name == null) stopSelf() else if (job == null) watch(name)
        return START_NOT_STICKY
    }

    @OptIn(FlowPreview::class)
    private fun watch(name: String) {
        job = name
        // Otherwise the download would stall soon after the screen turns off.
        awake = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "$packageName:download")
            .apply { acquire(MOST_TIME) }
        val manager = getSystemService(NotificationManager::class.java)
        scope.launch {
            // Android drops notifications that change too often.
            downloads.jobs.map { it[name]?.text ?: "" }.distinctUntilChanged().sample(1_000)
                .collect { manager.notify(NOTIFICATION, notification(name, it)) }
        }
        scope.launch {
            downloads.jobs.first { it[name]?.running != true }
            stopSelf()
        }
    }

    private fun notification(name: String?, text: String): Notification {
        getSystemService(NotificationManager::class.java).createNotificationChannel(
            NotificationChannel(CHANNEL, "Long downloads", NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java)
                .setAction(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),
            PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(
            this, 1, Intent(this, DownloadService::class.java).setAction(STOP).putExtra(JOB, name),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val counts = COUNTS.find(text)?.destructured?.toList()?.map(String::toInt)
        return NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_congress)
            .setContentTitle("Downloading votes")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setProgress(counts?.get(1) ?: 0, counts?.get(0) ?: 0, counts == null)
            .setContentIntent(open)
            .addAction(0, "Stop", stop)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()
    }

    /** Android 15 and newer allow about six hours a day. The rest resumes next time. */
    override fun onTimeout(startId: Int, fgsType: Int) {
        job?.let(downloads::stop)
        stopSelf()
    }

    override fun onDestroy() {
        scope.cancel()
        awake?.takeIf { it.isHeld }?.release()
        super.onDestroy()
    }

    companion object {
        const val JOB = "job"
        private const val STOP = "stop"
        private const val CHANNEL = "downloads"
        private const val NOTIFICATION = 1
        private const val MOST_TIME = 2 * 60 * 60 * 1000L
        private val COUNTS = Regex("""(\d+) of (\d+)""")
    }
}
