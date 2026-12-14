package org.skinhealth.capture

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

data class ServerConfig(
    val baseUrl: String,
    val cfAccessClientId: String = "",
    val cfAccessClientSecret: String = "",
)

data class UploadOutcome(
    val captureId: String,
    val sha256: String,
    val qualityScore: Double?,
    val pxPerMm: Double?,
)

/**
 * Uploads an app-private JPEG capture over HTTPS/TLS, verifies the server-returned SHA-256
 * matches the local file digest, and immediately deletes the local file from app-private filesDir.
 */
class SecureUploader(
    private val httpClient: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build(),
) {
    fun computeSha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(65536)
            while (true) {
                val read = input.read(buf)
                if (read <= 0) break
                digest.update(buf, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    suspend fun uploadAndDeleteAfterVerify(
        config: ServerConfig,
        spotId: String,
        shotType: String,
        privateCaptureFile: File,
        userNotes: String = "",
    ): UploadOutcome = withContext(Dispatchers.IO) {
        val normalizedBase = config.baseUrl.trim().trimEnd('/')
        require(normalizedBase.startsWith("https://")) {
            "Server URL must use https:// (TLS required for private skin captures)."
        }
        require(shotType == "overview" || shotType == "closeup") {
            "shotType must be 'overview' or 'closeup'."
        }

        val localSha = computeSha256(privateCaptureFile)
        val bodyBuilder = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("shot_type", shotType)
            .addFormDataPart("client_sha256", localSha)
            .addFormDataPart(
                "file",
                "$shotType.jpg",
                privateCaptureFile.asRequestBody("image/jpeg".toMediaType()),
            )
        if (userNotes.isNotBlank()) {
            bodyBuilder.addFormDataPart("user_notes", userNotes.trim())
        }

        val reqBuilder = Request.Builder()
            .url("$normalizedBase/api/v1/spots/$spotId/captures")
            .post(bodyBuilder.build())
        if (config.cfAccessClientId.isNotBlank() && config.cfAccessClientSecret.isNotBlank()) {
            reqBuilder.header("CF-Access-Client-Id", config.cfAccessClientId.trim())
            reqBuilder.header("CF-Access-Client-Secret", config.cfAccessClientSecret.trim())
        }

        httpClient.newCall(reqBuilder.build()).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IllegalStateException("Upload failed (${response.code}): $text")
            }
            val json = JSONObject(text)
            val serverSha = json.getString("sha256")
            if (!serverSha.equals(localSha, ignoreCase = true)) {
                throw IllegalStateException("Server SHA-256 verification failed; refusing silent drop.")
            }

            // Delete app-private file immediately after server SHA-256 verification succeeds
            if (privateCaptureFile.exists()) {
                privateCaptureFile.delete()
            }

            UploadOutcome(
                captureId = json.getString("id"),
                sha256 = serverSha,
                qualityScore = if (json.isNull("quality_score")) null else json.getDouble("quality_score"),
                pxPerMm = if (json.isNull("px_per_mm")) null else json.getDouble("px_per_mm"),
            )
        }
    }

    companion object {
        fun pendingDir(filesDir: File): File = File(filesDir, "pending_captures").apply { mkdirs() }

        fun purgePendingCaptures(filesDir: File) {
            pendingDir(filesDir).listFiles()?.forEach { it.delete() }
        }
    }
}
