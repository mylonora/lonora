import java.io.File
import java.util.Base64
import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

/*
 * Release signing.
 *
 * The signing identity never lives in this repository. It is read, in order, from:
 *   1. Environment variables (CI): LONORA_ANDROID_KEYSTORE (path), LONORA_ANDROID_KEYSTORE_PASSWORD,
 *      LONORA_ANDROID_KEY_ALIAS, LONORA_ANDROID_KEY_PASSWORD.
 *   2. A properties file named by LONORA_ANDROID_SIGNING_PROPERTIES, or by default
 *      $XDG_CONFIG_HOME/lonora/android-native/signing.properties (~/.config/... when unset), with
 *      keys storeFile, storePassword, keyAlias, keyPassword.
 * A release build without a complete identity fails instead of silently using the debug key.
 */
data class ReleaseSigning(val storeFile: File, val storePassword: String, val keyAlias: String, val keyPassword: String)

fun loadReleaseSigning(): ReleaseSigning? {
    val env = System.getenv()
    val envStore = env["LONORA_ANDROID_KEYSTORE"]
    if (!envStore.isNullOrBlank()) {
        val storePassword = env["LONORA_ANDROID_KEYSTORE_PASSWORD"]
        val alias = env["LONORA_ANDROID_KEY_ALIAS"]
        val keyPassword = env["LONORA_ANDROID_KEY_PASSWORD"] ?: storePassword
        require(!storePassword.isNullOrBlank() && !alias.isNullOrBlank() && !keyPassword.isNullOrBlank()) {
            "LONORA_ANDROID_KEYSTORE is set but the password or alias variables are missing."
        }
        return ReleaseSigning(File(envStore), storePassword, alias, keyPassword)
    }
    val configHome = env["XDG_CONFIG_HOME"]?.takeIf { it.isNotBlank() } ?: "${System.getProperty("user.home")}/.config"
    val propsFile = File(env["LONORA_ANDROID_SIGNING_PROPERTIES"] ?: "$configHome/lonora/android-native/signing.properties")
    if (!propsFile.isFile) return null
    val props = Properties().apply { propsFile.inputStream().use { load(it) } }
    val storePath = props.getProperty("storeFile") ?: return null
    val store = File(storePath).let { if (it.isAbsolute) it else File(propsFile.parentFile, storePath) }
    return ReleaseSigning(
        store,
        props.getProperty("storePassword") ?: return null,
        props.getProperty("keyAlias") ?: return null,
        props.getProperty("keyPassword") ?: props.getProperty("storePassword"),
    )
}

val releaseSigning = loadReleaseSigning()

/*
 * Distribution. `--dart-define=LONORA_DISTRIBUTION=play` makes the Google Play build: Dart turns
 * self-update off, and here the manifest loses its permissions and status receiver
 * (src/play/AndroidManifest.xml) and the `play_build` resource tells UpdateInstaller.kt. Without
 * it (or with another value) it is the lonora.io build. Flutter passes the dart-defines to Gradle
 * as the `dart-defines` property, comma-separated base64 `KEY=value` entries; the last one wins,
 * as in Dart.
 */
val playBuild: Boolean =
    findProperty("dart-defines")?.toString().orEmpty()
        .split(',')
        .filter { it.isNotEmpty() }
        .map { String(Base64.getDecoder().decode(it), Charsets.UTF_8) }
        .lastOrNull { it.startsWith("LONORA_DISTRIBUTION=") }
        ?.substringAfter('=') == "play"

android {
    namespace = "ai.lonora.android"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    buildFeatures {
        resValues = true
        buildConfig = false
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
        isCoreLibraryDesugaringEnabled = true
    }

    defaultConfig {
        applicationId = "ai.lonora.android"
        // Minimum: Android 8.0 (API 26).
        minSdk = 26
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        resValue("string", "app_name", "Lonora")
        resValue("bool", "play_build", playBuild.toString())
    }

    signingConfigs {
        if (releaseSigning != null) {
            create("release") {
                storeFile = releaseSigning.storeFile
                storePassword = releaseSigning.storePassword
                keyAlias = releaseSigning.keyAlias
                keyPassword = releaseSigning.keyPassword
                enableV1Signing = false
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
            resValue("string", "app_name", "Lonora Debug")
        }
        release {
            signingConfig = signingConfigs.findByName("release")
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    packaging {
        jniLibs {
            useLegacyPackaging = false
        }
    }
}

dependencies {
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.5")
    // Sign-in with Google (GoogleIdentity.kt): Credential Manager and Google's ID token option.
    implementation("androidx.credentials:credentials:1.5.0")
    implementation("androidx.credentials:credentials-play-services-auth:1.5.0")
    implementation("com.google.android.libraries.identity.googleid:googleid:1.1.1")
    // GoogleApiAvailability: whether the phone has Google Play services at all.
    implementation("com.google.android.gms:play-services-base:18.5.0")
}

androidComponents {
    onVariants { variant ->
        if (playBuild) {
            variant.sources.manifests.addStaticManifestFile("src/play/AndroidManifest.xml")
        } else if (variant.buildType == "release") {
            // The lonora.io APK is arm64 only. `--target-platform android-arm64` covers Flutter's
            // own libraries, and `ndk.abiFilters` did not reach prebuilt plugin libraries, so their
            // other ABIs are left out here (WebRTC: about 22 MB). Debug builds keep every ABI for
            // emulators; Google Play serves one ABI per device from the App Bundle.
            variant.packaging.jniLibs.excludes.addAll(
                listOf("**/armeabi-v7a/*.so", "**/x86/*.so", "**/x86_64/*.so"),
            )
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

// Refuse to produce an unsigned or debug-signed release artifact.
gradle.taskGraph.whenReady {
    val wantsRelease = allTasks.any { t ->
        t.project == project && (t.name.startsWith("assembleRelease") || t.name.startsWith("bundleRelease") || t.name.startsWith("packageRelease"))
    }
    if (wantsRelease && releaseSigning == null) {
        throw GradleException(
            "Release signing identity not found. Set LONORA_ANDROID_KEYSTORE* variables or create " +
                "~/.config/lonora/android-native/signing.properties (see apps/android/README.md).",
        )
    }
}
