package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Clear
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp

/** One tab's search, opened from the menu at the bottom. */
class Search(val hint: String, private val onText: (String) -> Unit = {}) {
    var text by mutableStateOf("")
        private set
    var open by mutableStateOf(false)
        private set
    /** Set until the field has the keyboard, so that turning the phone does not bring it back. */
    var wantsKeyboard by mutableStateOf(false)

    fun start() {
        open = true
        wantsKeyboard = true
    }

    fun type(value: String) {
        text = value
        onText(value)
    }

    fun close() {
        type("")
        open = false
        wantsKeyboard = false
    }
}

@Composable
fun SearchField(search: Search, onDone: () -> Unit, modifier: Modifier = Modifier) = Box(modifier) {
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val field = remember { FocusRequester() }
    LaunchedEffect(search.wantsKeyboard) {
        if (!search.wantsKeyboard) return@LaunchedEffect
        field.requestFocus()
        keyboard?.show()
        search.wantsKeyboard = false
    }
    // Android 8 focuses the first thing on a new screen. Without this, the keyboard would open.
    Spacer(Modifier.size(1.dp).focusable())
    OutlinedTextField(
        search.text, search::type, Modifier.fillMaxWidth().focusRequester(field),
        singleLine = true,
        placeholder = { Text(search.hint, maxLines = 1) },
        leadingIcon = { Icon(Icons.Filled.Search, null) },
        trailingIcon = {
            val empty = search.text.isEmpty()
            IconButton({ if (empty) search.close() else search.type("") }) {
                Icon(Icons.Filled.Clear, if (empty) "Close search" else "Clear search")
            }
        },
        keyboardOptions = KeyboardOptions(
            KeyboardCapitalization.Words, autoCorrectEnabled = false, imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions {
            focus.clearFocus()
            onDone()
        },
    )
}
