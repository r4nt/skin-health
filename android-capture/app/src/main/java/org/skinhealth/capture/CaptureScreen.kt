package org.skinhealth.capture

import android.view.MotionEvent
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.FocusMeteringAction
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID

@Composable
fun CaptureScreen() {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val scope = rememberCoroutineScope()
    val uploader = remember { SecureUploader() }

    var serverUrl by remember { mutableStateOf("https://") }
    var spotId by remember { mutableStateOf("") }
    var shotType by remember { mutableStateOf("closeup") }
    var cfClientId by remember { mutableStateOf("") }
    var cfClientSecret by remember { mutableStateOf("") }
    var statusMessage by remember { mutableStateOf("Ready — tap preview to lock macro focus.") }
    var busy by remember { mutableStateOf(false) }

    var linearZoom by remember { mutableFloatStateOf(0f) }
    var torchOn by remember { mutableStateOf(false) }
    var boundCamera by remember { mutableStateOf<Camera?>(null) }
    val imageCapture = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
            .build()
    }

    // Sweep any leftover app-private captures on exit
    DisposableEffect(Unit) {
        onDispose {
            SecureUploader.purgePendingCaptures(context.filesDir)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text("skin-health Private CameraX Capture (filesDir only · zero gallery)")

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = serverUrl,
                onValueChange = { serverUrl = it },
                label = { Text("HTTPS Server URL") },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = spotId,
                onValueChange = { spotId = it },
                label = { Text("Spot UUID") },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = cfClientId,
                onValueChange = { cfClientId = it },
                label = { Text("CF Access ID (optional)") },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = cfClientSecret,
                onValueChange = { cfClientSecret = it },
                label = { Text("CF Access Secret (optional)") },
                singleLine = true,
                modifier = Modifier.weight(1f),
            )
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f),
        ) {
            AndroidView(
                modifier = Modifier.fillMaxSize(),
                factory = { ctx ->
                    val previewView = PreviewView(ctx)
                    val providerFuture = ProcessCameraProvider.getInstance(ctx)
                    providerFuture.addListener(
                        {
                            val cameraProvider = providerFuture.get()
                            val preview = Preview.Builder().build().also {
                                it.surfaceProvider = previewView.surfaceProvider
                            }
                            cameraProvider.unbindAll()
                            boundCamera = cameraProvider.bindToLifecycle(
                                lifecycleOwner,
                                CameraSelector.DEFAULT_BACK_CAMERA,
                                preview,
                                imageCapture,
                            )
                        },
                        ContextCompat.getMainExecutor(ctx),
                    )

                    // Tap-to-focus for sharp macro locking
                    previewView.setOnTouchListener { view, event ->
                        if (event.action == MotionEvent.ACTION_UP) {
                            val point = previewView.meteringPointFactory.createPoint(event.x, event.y)
                            val action = FocusMeteringAction.Builder(point).build()
                            boundCamera?.cameraControl?.startFocusAndMetering(action)
                            view.performClick()
                        }
                        true
                    }
                    previewView
                },
            )
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            Text("Zoom", modifier = Modifier.padding(top = 12.dp))
            Slider(
                value = linearZoom,
                onValueChange = { next ->
                    linearZoom = next
                    boundCamera?.cameraControl?.setLinearZoom(next)
                },
                modifier = Modifier.weight(1f),
            )
            Button(
                onClick = {
                    torchOn = !torchOn
                    boundCamera?.cameraControl?.enableTorch(torchOn)
                },
            ) {
                Text(if (torchOn) "Torch On" else "Torch Off")
            }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            Button(
                onClick = { shotType = if (shotType == "closeup") "overview" else "closeup" },
                enabled = !busy,
            ) {
                Text("Shot: $shotType")
            }
            Button(
                modifier = Modifier.weight(1f),
                enabled = !busy && spotId.isNotBlank(),
                onClick = {
                    busy = true
                    statusMessage = "Capturing to app-private filesDir..."
                    val privateFile = File(
                        SecureUploader.pendingDir(context.filesDir),
                        "${UUID.randomUUID()}.jpg",
                    )
                    val outputOptions = ImageCapture.OutputFileOptions.Builder(privateFile).build()
                    imageCapture.takePicture(
                        outputOptions,
                        ContextCompat.getMainExecutor(context),
                        object : ImageCapture.OnImageSavedCallback {
                            override fun onImageSaved(output: ImageCapture.OutputFileResults) {
                                statusMessage = "Uploading over TLS & verifying SHA-256..."
                                scope.launch {
                                    try {
                                        val res = uploader.uploadAndDeleteAfterVerify(
                                            config = ServerConfig(
                                                baseUrl = serverUrl,
                                                cfAccessClientId = cfClientId,
                                                cfAccessClientSecret = cfClientSecret,
                                            ),
                                            spotId = spotId.trim(),
                                            shotType = shotType,
                                            privateCaptureFile = privateFile,
                                        )
                                        statusMessage = "Verified & local file deleted! " +
                                            "id=${res.captureId.take(8)} " +
                                            "qa=${res.qualityScore?.let { "${(it * 100).toInt()}%" } ?: "n/a"} " +
                                            "scale=${res.pxPerMm?.let { "%.1f px/mm".format(it) } ?: "uncalibrated"}"
                                    } catch (exc: Exception) {
                                        privateFile.delete()
                                        statusMessage = "Error (local file wiped): ${exc.message}"
                                    } finally {
                                        busy = false
                                    }
                                }
                            }

                            override fun onError(exc: ImageCaptureException) {
                                privateFile.delete()
                                statusMessage = "Capture failed: ${exc.message}"
                                busy = false
                            }
                        },
                    )
                },
            ) {
                Text(if (busy) "Working..." else "Capture & Upload")
            }
        }

        Text(statusMessage)
    }
}
