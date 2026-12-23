package io.github.compiledyet.politicianstattracker.ui

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.layout.Box
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.io.File

/** Shares a list as a CSV file. `write` makes the file and gives its path. */
@Composable
fun ShareButton(write: suspend () -> String?) = ShareButton(listOf("")) { write() }

/** With several lists on the screen, asks which one. */
@Composable
fun ShareButton(lists: List<String>, write: suspend (String) -> String?) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var choosing by remember { mutableStateOf(false) }

    fun share(list: String) {
        scope.launch {
            val path = try {
                write(list)
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                null
            }
            if (path != null) shareCsv(context, File(path))
            else Toast.makeText(context, "The file could not be made.", Toast.LENGTH_LONG).show()
        }
    }

    Box {
        IconButton({ if (lists.size == 1) share(lists[0]) else choosing = true }) {
            Icon(Icons.Filled.Share, "Share as CSV")
        }
        DropdownMenu(choosing, { choosing = false },
            containerColor = MaterialTheme.colorScheme.surfaceContainerHighest) {
            lists.forEach { list ->
                DropdownMenuItem({ Text(list) }, {
                    choosing = false
                    share(list)
                })
            }
        }
    }
}

private fun shareCsv(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
    val send = Intent(Intent.ACTION_SEND).setType("text/csv")
        .putExtra(Intent.EXTRA_STREAM, uri).putExtra(Intent.EXTRA_SUBJECT, file.nameWithoutExtension)
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    send.clipData = ClipData.newRawUri(file.name, uri) // the permission covers what is in here
    context.startActivity(Intent.createChooser(send, null))
}
