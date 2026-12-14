from __future__ import annotations

from pathlib import Path
import hashlib
import shutil
import subprocess

from pyloe.config.schema import BuildSpec, TargetSpec
from pyloe.container.format import PloeContainer
from pyloe.runtimes.base import RuntimeBundle
from .base import BuildArtifact


ANDROID_ABI = {
    "arm64": "arm64-v8a",
    "arm32": "armeabi-v7a",
    "x86_64": "x86_64",
    "x86_32": "x86",
}


class AndroidApkBackend:
    name = "android-apk"

    def supports(self, target: TargetSpec) -> bool:
        return target.os == "android" and target.format.value == "apk"

    def build(self, spec: BuildSpec, target: TargetSpec, container: PloeContainer, runtime: RuntimeBundle, work_dir: Path) -> BuildArtifact:
        app = spec.resolved_name()
        out_dir = spec.output_dir / target.triple
        project = out_dir / f"{app}-android"
        if project.exists():
            shutil.rmtree(project)
        (project / "app/src/main/assets").mkdir(parents=True)
        (project / "app/src/main/java/com/pyloe/runtime").mkdir(parents=True)
        (project / "app/src/main/res/values").mkdir(parents=True)
        (project / "app/src/main/res/drawable").mkdir(parents=True)
        abi = ANDROID_ABI[target.arch]
        (project / f"app/src/main/jniLibs/{abi}").mkdir(parents=True)

        container.dump(project / "app/src/main/assets/payload.ploe")
        self._write_gradle_files(project, app)
        self._write_manifest(project, app)
        self._write_java(project, app)
        self._write_resources(project, app, spec)
        if runtime.python_executable and runtime.python_executable.exists():
            # Placeholder: real build bundles libpython and interpreter per ABI
            shutil.copy2(runtime.python_executable, project / f"app/src/main/jniLibs/{abi}/libpyloe-python.so")
        else:
            (project / f"app/src/main/jniLibs/{abi}/RUNTIME_MISSING.txt").write_text(runtime.metadata.get("reason", "missing runtime"), encoding="utf-8")

        apk_path = project / "app/build/outputs/apk/debug/app-debug.apk"
        notes = ["Android Gradle project generated."]
        gradle = shutil.which("gradle") or shutil.which("./gradlew")
        if gradle:
            try:
                subprocess.run([gradle, "assembleDebug"], cwd=project, check=False, capture_output=True, text=True)
                if apk_path.exists():
                    notes.append("Gradle assembleDebug executed.")
                else:
                    notes.append("Gradle ran but APK not found; check Android SDK/NDK setup.")
            except Exception as e:
                notes.append(f"Gradle execution failed: {e}")
        else:
            notes.append("Gradle not found; generated project only. Install Android SDK/NDK and Gradle to build APK.")
        out_path = apk_path if apk_path.exists() else project
        digest = hashlib.sha256(out_path.read_bytes() if out_path.is_file() else b"android-project").hexdigest()
        return BuildArtifact(target=target, output_path=out_path, format="apk", size=_path_size(out_path), checksum_sha256=digest, notes=notes)

    def _write_gradle_files(self, project: Path, app: str) -> None:
        (project / "settings.gradle").write_text(f"rootProject.name='{app}'\ninclude(':app')\n", encoding="utf-8")
        (project / "build.gradle").write_text("plugins { id 'com.android.application' version '8.5.2' apply false }\n", encoding="utf-8")
        (project / "app/build.gradle").write_text(f"""
plugins {{ id 'com.android.application' }}
android {{
    namespace 'com.pyloe.{app.lower().replace('-', '_')}'
    compileSdk 34
    defaultConfig {{
        applicationId 'com.pyloe.{app.lower().replace('-', '_')}'
        minSdk 24
        targetSdk 34
        versionCode 1
        versionName '0.1.0'
    }}
}}
dependencies {{}}
""", encoding="utf-8")
        (project / "gradle.properties").write_text("android.useAndroidX=true\n", encoding="utf-8")

    def _write_manifest(self, project: Path, app: str) -> None:
        pkg = f"com.pyloe.{app.lower().replace('-', '_')}"
        (project / "app/src/main/AndroidManifest.xml").write_text(f"""<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{pkg}">
  <application android:label="{app}" android:icon="@drawable/pyloe_icon" android:allowBackup="true">
    <activity android:name=".MainActivity" android:exported="true">
      <intent-filter>
        <action android:name="android.intent.action.MAIN" />
        <category android:name="android.intent.category.LAUNCHER" />
      </intent-filter>
    </activity>
  </application>
</manifest>
""", encoding="utf-8")

    def _write_java(self, project: Path, app: str) -> None:
        pkg = f"com.pyloe.{app.lower().replace('-', '_')}"
        pkg_path = project / "app/src/main/java" / Path(*pkg.split("."))
        pkg_path.mkdir(parents=True, exist_ok=True)
        (pkg_path / "MainActivity.java").write_text(f"""package {pkg};
import android.app.Activity;
import android.os.Bundle;
import android.widget.TextView;
public class MainActivity extends Activity {{
  @Override protected void onCreate(Bundle savedInstanceState) {{
    super.onCreate(savedInstanceState);
    TextView tv = new TextView(this);
    tv.setText("PyLOE bundle '{app}' installed.\\nNative Python bootstrap runtime integration required for execution.");
    setContentView(tv);
  }}
}}
""", encoding="utf-8")

    def _write_resources(self, project: Path, app: str, spec: BuildSpec) -> None:
        (project / "app/src/main/res/values/strings.xml").write_text(f"<resources><string name=\"app_name\">{app}</string></resources>\n", encoding="utf-8")
        icon = spec.icon.path
        if icon and Path(icon).exists():
            shutil.copy2(icon, project / "app/src/main/res/drawable/pyloe_icon.png")
        else:
            # minimal placeholder png? write a tiny text marker; real build should provide icon
            (project / "app/src/main/res/drawable/pyloe_icon.xml").write_text(
                '<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">'
                '<path android:fillColor="#3DDC84" android:pathData="M0,0h108v108h-108z"/>'
                '<path android:fillColor="#FFFFFF" android:pathData="M20,54h68v8h-68z"/></vector>\n',
                encoding="utf-8",
            )


def _path_size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
