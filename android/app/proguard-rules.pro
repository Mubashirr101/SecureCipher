# Methods called from JavaScript must keep their names.
-keepclassmembers class io.github.mubashirr101.securecipher.NativeBridge {
    @android.webkit.JavascriptInterface <methods>;
}
