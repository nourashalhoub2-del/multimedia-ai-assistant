allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}

// Flutter invokes the unqualified `assembleDebug` task from the root project.
// Define it here so Gradle builds the application only; otherwise Gradle also
// assembles publication AARs for every plugin subproject (including CameraX).
tasks.register("assembleDebug") {
    group = "build"
    description = "Assembles the ViewSense debug application APK."
    dependsOn(":app:assembleDebug")
}
