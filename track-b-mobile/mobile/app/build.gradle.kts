plugins {
    id("com.android.application")
    kotlin("android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.google.devtools.ksp")
}
android {
    namespace = "dz.connectedrelief.app"
    compileSdk = 36
    defaultConfig {
        applicationId = "dz.connectedrelief.app"
        minSdk = 26
        targetSdk = 36
        versionCode = 2
        versionName = "1.1"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    sourceSets["main"].assets.srcDir(rootProject.file(".demo/public"))
    sourceSets["test"].java.srcDir("src/testSupport/kotlin")
    sourceSets["androidTest"].java.srcDir("src/testSupport/kotlin")
    testOptions.unitTests.isIncludeAndroidResources = true
    packaging { resources.excludes += setOf("META-INF/versions/9/OSGI-INF/MANIFEST.MF", "META-INF/DEPENDENCIES") }
}
ksp { arg("room.schemaLocation", "$projectDir/schemas") }
dependencies {
    implementation(project(":core"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation(platform("androidx.compose:compose-bom:2025.05.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.room:room-runtime:2.7.2")
    implementation("androidx.room:room-ktx:2.7.2")
    ksp("androidx.room:room-compiler:2.7.2")
    implementation("com.google.android.gms:play-services-nearby:19.3.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.test:core:1.6.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
}

tasks.withType<Test>().configureEach {
    systemProperty("robolectric.dependency.repo.url","https://repo.maven.apache.org/maven2")
    systemProperty("relief.v1Schema", file("schemas/dz.connectedrelief.app.ReliefDb/1.json").absolutePath)
    systemProperty("relief.golden", rootProject.file("../protocol/fixtures").absolutePath)
    inputs.property("liveGateway", providers.gradleProperty("reliefLiveTest").orElse(""))
    providers.gradleProperty("captureEvidence").orNull?.let {
        systemProperty("relief.evidence", rootProject.file("../../docs/evidence").absolutePath)
    }
    maxHeapSize = "650m"
}
