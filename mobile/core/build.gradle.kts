plugins { kotlin("jvm") }
kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }
java { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
dependencies {
    implementation("org.bouncycastle:bcprov-jdk18on:1.84")
    testImplementation("junit:junit:4.13.2")
}

tasks.test { systemProperty("relief.golden", rootProject.file("../protocol/fixtures").absolutePath) }
tasks.register<Exec>("interopTest") {
    dependsOn(tasks.testClasses)
    environment("RELIEF_TEST_CLASSPATH", sourceSets.test.get().runtimeClasspath.asPath)
    commandLine("python3", rootProject.file("../tools/test_interop.py"))
}
