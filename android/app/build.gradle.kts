plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("com.chaquo.python")
}

// The desktop and Android apps share one version number.
val appVersion = Regex("""__version__ = "(\d+)\.(\d+)\.(\d+)"""")
    .find(file("../../src/politician_stat_tracker/__init__.py").readText())!!
    .destructured.toList().map(String::toInt)

android {
    namespace = "io.github.compiledyet.politicianstattracker"
    compileSdk { version = release(37) { minorApiLevel = 2 } }

    defaultConfig {
        applicationId = "io.github.compiledyet.politicianstattracker"
        minSdk = 26
        targetSdk = 37
        versionName = appVersion.joinToString(".")
        versionCode = appVersion.let { (major, minor, patch) -> major * 10000 + minor * 100 + patch }
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") } // x86_64 is for emulators
    }
    buildTypes {
        // A separate app, so that test builds can sit beside the released one.
        debug { applicationIdSuffix = ".debug" }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.13"
        // Keep these in step with pyproject.toml. The desktop's PySide6 and keyring are not used.
        pip { install("-r", "requirements.txt") }
    }
    sourceSets.getByName("main") {
        srcDir("../../src")
        exclude("politician_stat_tracker/ui/**", "politician_stat_tracker/__main__.py", "**/*.egg-info/**")
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.navigation:navigation-compose:2.10.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.11.1")
    implementation("androidx.core:core-ktx:1.20.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.13.0")

    androidTestImplementation(platform("androidx.compose:compose-bom:2026.12.00"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test:runner:1.7.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
