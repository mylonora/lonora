{{flutter_js}}
{{flutter_build_config}}

// No service worker; the app draws inside #app; fonts for scripts the app does not bundle come
// from this folder (fonts/, filled by tool/build_demo_web.sh), never from another host.
_flutter.loader.load({
  config: {
    hostElement: document.getElementById("app"),
    fontFallbackBaseUrl: "fonts/",
  },
});
