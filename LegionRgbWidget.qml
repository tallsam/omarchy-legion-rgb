import QtQuick
import Quickshell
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
// available here the way it is in the overlay. Third-party plugins always
// live at ~/.config/omarchy/plugins/<id>/ (see shell/README.md), and this
// plugin's id is fixed, so that path is resolved directly instead.
BarWidget {
  id: root
  moduleName: "sam.legion-rgb"

  readonly property string pluginBin: Quickshell.env("HOME") + "/.config/omarchy/plugins/sam.legion-rgb/bin"

  function tool(name) {
    return "'" + (root.pluginBin + "/" + name).replace(/'/g, "'\\''") + "'"
  }

  property string mode: "accent"
  property color tint: root.bar ? root.bar.barForeground : Color.foreground

  visible: true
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
        } catch (e) {}
      }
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
    text: ""
    foreground: root.tint
    useActiveColor: false
    slotSize: Style.bar.statusSlot
    fontSize: Style.font.caption
    tooltipText: "Legion RGB — " + root.mode
    onPressed: if (root.bar) root.bar.run("omarchy-shell shell toggle sam.legion-rgb")
  }
}
