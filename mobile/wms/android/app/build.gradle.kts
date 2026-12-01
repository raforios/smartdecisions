import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// The release key never enters the repository: key.properties (passwords,
// alias and the keystore's path, relative to this folder) sits beside it,
// ignored, and is kept with the databases' passwords.
val releaseKey = Properties().apply {
    val file = rootProject.file("key.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

android {
    namespace = "bo.com.bearsoft.wms"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "bo.com.bearsoft.wms"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        create("release") {
            if (releaseKey.isNotEmpty()) {
                storeFile = file(releaseKey.getProperty("storeFile"))
                storePassword = releaseKey.getProperty("storePassword")
                keyAlias = releaseKey.getProperty("keyAlias")
                keyPassword = releaseKey.getProperty("keyPassword")
            }
        }
    }

    // One APK per look: the same app, with VENDER's icon for the companies
    // that come through VENDER and BearSoft's for the rest. Each flavor
    // keeps its icon in src/<flavor>/res.
    flavorDimensions += "brand"
    productFlavors {
        create("vender") { dimension = "brand" }
        create("bearsoft") { dimension = "brand" }
    }

    buildTypes {
        release {
            // Without the release key (a computer that only develops), the
            // debug key, so `flutter run --release` still works.
            signingConfig = if (releaseKey.isNotEmpty()) signingConfigs.getByName("release")
                            else signingConfigs.getByName("debug")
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

// A release carries 64-bit ARM only, the phones and tablets of the last five
// years. Flutter's own ABI filters win over the build type's, so the other
// processors' libraries are left out when packaging: otherwise the plugins'
// ride along, and a 32-bit device installs an app that cannot open.
androidComponents {
    onVariants(selector().withBuildType("release")) { variant ->
        variant.packaging.jniLibs.excludes.addAll(
            listOf("lib/armeabi-v7a/**", "lib/x86/**", "lib/x86_64/**"))
    }
}
