package io.github.compiledyet.politicianstattracker

import android.app.Application
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

class App : Application() {
    /** Outlives every screen, so a download goes on when the phone is turned or a tab closed. */
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    val backend by lazy { Backend(this) }
    val downloads by lazy { Downloads(this) }

    override fun onCreate() {
        super.onCreate()
        backend.warmUp()
    }
}
