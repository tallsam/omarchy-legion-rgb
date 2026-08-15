import QtQuick
import Quickshell.Io
import qs.Commons
import qs.Ui

// Bar indicator for the Legion RGB plugin. Read-only: it shells out to
// `omarchy-legion-rgb status` to show the live mode and tint the glyph, and
// clicking it opens the LegionRgb.qml picker over shell IPC. It never writes
// to the device or to the plugin's config — that stays exclusively the CLI's
// job so it keeps working when Quickshell isn't running (boot hooks).
//
// Bar widgets are instantiated as bare components — the host injects `bar`,
// `moduleName`, and `settings` (see plugins/bar/Bar.qml's ModuleSlot.
// injectProps), but never `manifest`, so manifest.__sourceDir isn't
// available here the way it is in the overlay. Qt.resolvedUrl resolves
// relative to this file's own location instead — the same mechanism
// plugins/panels/clock/BarWidget.qml (Qt.resolvedUrl("Panel.qml")) and
// plugins/agents/Panel.qml (Qt.resolvedUrl("assets/...")) use to find their
// own install directory — so this works for any plugin id or install
// location without hardcoding either. decodeURIComponent undoes any
// percent-encoding (e.g. spaces) the URL form would otherwise leave in a
// path destined for a shell command line.
BarWidget {
  id: root
  moduleName: "sam.legion-rgb"

  readonly property string pluginBin: decodeURIComponent(String(Qt.resolvedUrl("bin")).replace(/^file:\/\//, ""))

  function tool(name) {
    return "'" + (root.pluginBin + "/" + name).replace(/'/g, "'\\''") + "'"
  }

  function notifyFailure(message) {
    Util.execDetached(
      "omarchy-notification-send -u critical " + Util.shellQuote("Legion RGB") + " " + Util.shellQuote(message)
    )
  }

  property string mode: "accent"
  property color tint: root.bar ? root.bar.barForeground : Color.foreground

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function refresh() {
    if (!statusProc.running) statusProc.running = true
  }

  Process {
    id: statusProc
    command: ["bash", "-lc", root.tool("omarchy-legion-rgb") + " status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var parsed = JSON.parse(text)
          if (parsed.mode) root.mode = parsed.mode
          var color = parsed.override || parsed.accent
          if (color) root.tint = color
        } catch (e) {
          // Malformed/empty output — most likely a non-zero exit already
          // reported below. Leaving mode/tint untouched here is deliberate;
          // it's the stale-tint fallback that no longer happens silently.
        }
      }
    }
    onExited: function(exitCode) {
      if (exitCode !== 0)
        root.notifyFailure("Could not read status (exit code " + exitCode + ")")
    }
  }

  Timer {
    interval: 30000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\uf11c"
    foreground: root.tint
    useActiveColor: false
    slotSize: Style.bar.statusSlot
    fontSize: Style.font.caption
    tooltipText: "Legion RGB — " + root.mode
    onPressed: if (root.bar) root.bar.run("omarchy-shell shell toggle sam.legion-rgb")
  }
}
