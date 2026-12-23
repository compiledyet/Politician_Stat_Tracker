package io.github.compiledyet.politicianstattracker

import android.Manifest
import android.content.Context
import android.os.Build
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.v2.createEmptyComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.test.core.app.ActivityScenario
import androidx.test.platform.app.InstrumentationRegistry
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule

/** The real screens and the real Python code, on made-up data (assets/seed.py). */
abstract class AppTest {
    @get:Rule val screen = createEmptyComposeRule()
    protected lateinit var activity: ActivityScenario<MainActivity>
    protected val app get() =
        InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as App

    @Before fun prepare() {
        if (Build.VERSION.SDK_INT >= 33) InstrumentationRegistry.getInstrumentation().uiAutomation
            .grantRuntimePermission(app.packageName, Manifest.permission.POST_NOTIFICATIONS)
        app.getSharedPreferences("api_keys", Context.MODE_PRIVATE).edit().clear().commit()
        synchronized(LOCK) {
            if (!Python.isStarted()) Python.start(AndroidPlatform(app))
            if (seed == null) {
                Python.getInstance().getModule("bridge").callAttr("start", app.filesDir.path)
                val source = InstrumentationRegistry.getInstrumentation().context.assets
                    .open("seed.py").bufferedReader().readText()
                val python = Python.getInstance()
                seed = python.builtins.callAttr("dict").also {
                    python.builtins.callAttr("exec", source, it)
                }
            }
        }
    }

    @After fun close() {
        app.downloads.jobs.value.filterValues { it.running }.keys.forEach(app.downloads::stop)
        if (::activity.isInitialized) activity.close()
        screen.waitUntil(WAIT) { app.downloads.jobs.value.values.none { it.running } }
    }

    protected fun open(data: String = "fill") {
        seed!!.callAttr("get", data)!!.call()
        activity = ActivityScenario.launch(MainActivity::class.java)
    }

    protected fun see(text: String) {
        screen.waitUntil(WAIT) {
            screen.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
    }

    protected fun gone(text: String) =
        assertTrue(text, screen.onAllNodesWithText(text, substring = true)
            .fetchSemanticsNodes().isEmpty())

    protected fun tap(text: String) {
        see(text)
        screen.onNodeWithText(text).performClick()
    }

    /** Opens the search of the tab on screen from the menu, and types. */
    protected fun search(hint: String, text: String) {
        tap("Search")
        see(hint)
        screen.onNode(hasSetTextAction()).performTextInput(text)
    }

    protected companion object {
        const val WAIT = 15_000L
        val LOCK = Any()
        var seed: PyObject? = null
    }
}
