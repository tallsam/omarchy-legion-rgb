import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import qs.Commons
import qs.Ui

// Mode picker overlay for the Legion RGB plugin. Never talks to the device —
// every state change goes through bin/omarchy-legion-rgb, so the CLI (and the
// boot/theme hooks that call it directly) stays the single writer of the
// hardware and of ~/.config/omarchy/legion-rgb.json.
Item {
  id: root

  property var shell: null
  property var manifest: null

  // This plugin is self-contained: bin/ lives alongside this file in the
  // plugin's own directory (manifest.__sourceDir is stamped by the plugin
  // registry). Resolving tools there means the picker works on any Omarchy
  // install without depending on PATH.
  property string pluginBin: (root.manifest && root.manifest.__sourceDir)
    ? root.manifest.__sourceDir.replace(/\/$/, "") + "/bin"
    : ""

  function tool(name) {
    if (root.pluginBin)
      return "'" + (root.pluginBin + "/" + name).replace(/'/g, "'\\''") + "'"
    // pluginBin isn't resolved yet (manifest not delivered). The bare name
    // is not on PATH — falling back to it used to silently no-op. Fail the
    // shell command instead so the caller's onExited notices and reports it.
    console.warn("Legion RGB: pluginBin is not resolved — refusing the bare '" + name + "' fallback")
    return "false"
  }

  // Surfaces a CLI/process failure to the user, since the picker itself has
  // no persistent status area. Same pattern bin/omarchy-legion-rgb-menu-entry
  // uses.
  function notifyFailure(message) {
    Util.execDetached(
      "omarchy-notification-send -u critical " + Util.shellQuote("Legion RGB") + " " + Util.shellQuote(message)
    )
  }

  property bool opened: false
  property string currentMode: "accent"
  property int selectedIndex: 0

  readonly property var modes: [
    { key: "accent",  label: "Accent",  detail: "Everything in the theme accent" },
    { key: "layered", label: "Layered", detail: "Keys accent, strip muted" },
    { key: "palette", label: "Palette", detail: "Theme colours across key regions" },
    { key: "effect",  label: "Effect",  detail: "Animated, cycling the theme palette" }
  ]

  // Shares the [menu] surface tokens — themes that style the menu also
  // style this picker.
  property color background: Color.menu.background
  property color foreground: Color.menu.text
  property color border: Color.menu.border
  property var borderSpec: Border.surfaceSpec("menu", "border", border, Math.max(1, Style.space(2)))
  property color scrim: Color.menu.scrim
  property color selectedBackground: Color.menu.selectedBackground
  property color selectedText: Color.menu.selectedText
  readonly property int cornerRadius: Style.cornerRadius
  property string fontFamily: Style.font.menuFamily
  property int contentMargin: Style.spacing.panelPadding
  property int contentSpacing: Style.spacing.md
  property int cardWidth: Math.min(Style.space(340), panel.width - Style.gapsOut * 2)
  property int cardHeight: Math.min(Style.space(320), panel.height - Style.gapsOut * 2)
  property int headerHeight: Math.max(Style.space(34), Style.font.title + Style.spacing.controlPaddingY * 2)
  property int rowHeight: Math.max(Style.space(46), Style.font.body + Style.spacing.controlPaddingY * 2)

  function open(payloadJson) {
    root.opened = true
    root.reload()
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  }

  function close() {
    root.opened = false
  }

  function dismiss() {
    root.opened = false
    if (root.shell && typeof root.shell.hide === "function")
      root.shell.hide((root.manifest && root.manifest.id) || "sam.legion-rgb")
  }

  function toggle() {
    if (root.opened) root.dismiss()
    else root.open("{}")
  }

  function reload() {
    statusProc.running = true
  }

  function indexForMode(mode) {
    for (var i = 0; i < root.modes.length; i++)
      if (root.modes[i].key === mode) return i
    return 0
  }

  function select(delta) {
    root.selectedIndex = (root.selectedIndex + delta + root.modes.length) % root.modes.length
  }

  function activateIndex(index) {
    if (index < 0 || index >= root.modes.length) return
    root.setMode(root.modes[index].key)
  }

  function setMode(mode) {
    applyProc.mode = mode
    applyProc.running = true
  }

  Process {
    id: statusProc
    command: ["bash", "-lc", root.tool("omarchy-legion-rgb") + " status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var parsed = JSON.parse(text)
          if (parsed.mode) {
            root.currentMode = parsed.mode
            root.selectedIndex = root.indexForMode(parsed.mode)
          }
        } catch (e) {}
      }
    }
    onExited: function(exitCode) {
      if (exitCode !== 0)
        root.notifyFailure("Could not read status (exit code " + exitCode + ")")
    }
  }

  Process {
    id: applyProc
    property string mode: ""
    command: ["bash", "-lc",
      root.tool("omarchy-legion-rgb") + " mode " + Util.shellQuote(applyProc.mode) + " && " +
      root.tool("omarchy-legion-rgb") + " apply"]
    onExited: function(exitCode) {
      if (exitCode !== 0) {
        root.notifyFailure("Failed to set mode to " + applyProc.mode + " (exit code " + exitCode + ")")
        return
      }
      root.currentMode = applyProc.mode
      root.selectedIndex = root.indexForMode(applyProc.mode)
      root.dismiss()
    }
  }

  PanelWindow {
    id: panel
    visible: root.opened
    anchors { top: true; bottom: true; left: true; right: true }
    color: "transparent"
    WlrLayershell.namespace: "sam-legion-rgb"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
    exclusionMode: ExclusionMode.Ignore

    Rectangle {
      anchors.fill: parent
      color: root.scrim
    }

    MouseArea {
      anchors.fill: parent
      onClicked: root.dismiss()
    }

    BorderSurface {
      id: card
      width: root.cardWidth
      height: root.cardHeight
      radius: root.cornerRadius
      anchors.centerIn: parent
      color: root.background
      borderSpec: root.borderSpec
      padding: root.contentMargin

      MouseArea { anchors.fill: parent; onClicked: {} }

      Item {
        id: keyCatcher
        anchors.fill: parent
        focus: true

        Keys.priority: Keys.BeforeItem
        Keys.onPressed: function(event) {
          if (event.key === Qt.Key_Escape) {
            root.dismiss()
            event.accepted = true
          } else if (event.key === Qt.Key_Up) {
            root.select(-1)
            event.accepted = true
          } else if (event.key === Qt.Key_Down) {
            root.select(1)
            event.accepted = true
          } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.activateIndex(root.selectedIndex)
            event.accepted = true
          }
        }
      }

      Column {
        anchors.fill: parent
        anchors.topMargin: card.contentTopInset
        anchors.rightMargin: card.contentRightInset
        anchors.bottomMargin: card.contentBottomInset
        anchors.leftMargin: card.contentLeftInset
        spacing: root.contentSpacing

        Item {
          width: parent.width
          height: root.headerHeight

          Text {
            text: "Legion RGB"
            color: root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.heading
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            elide: Text.ElideRight
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(2)

          Repeater {
            model: root.modes

            Rectangle {
              id: rowDelegate
              required property int index
              required property var modelData

              readonly property bool hasCursor: index === root.selectedIndex
              readonly property bool isCurrent: modelData.key === root.currentMode

              width: parent.width
              height: root.rowHeight
              radius: root.cornerRadius
              color: hasCursor ? root.selectedBackground : "transparent"

              Column {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: Style.space(10)
                anchors.right: checkMark.left
                anchors.rightMargin: Style.space(10)
                spacing: Style.space(2)

                Text {
                  text: rowDelegate.modelData.label
                  color: root.foreground
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.body
                  elide: Text.ElideRight
                  width: parent.width
                }

                Text {
                  text: rowDelegate.modelData.detail
                  color: root.foreground
                  opacity: 0.6
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                  elide: Text.ElideRight
                  width: parent.width
                }
              }

              Text {
                id: checkMark
                visible: rowDelegate.isCurrent
                text: "✓"
                color: root.selectedText
                font.family: root.fontFamily
                font.pixelSize: Style.font.title
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                anchors.rightMargin: Style.space(10)
              }

              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: if (containsMouse) root.selectedIndex = rowDelegate.index
                onClicked: {
                  root.selectedIndex = rowDelegate.index
                  root.activateIndex(rowDelegate.index)
                }
              }
            }
          }
        }
      }
    }
  }

  // First-run self-setup: `omarchy-legion-rgb setup` (lib/setup.py) installs
  // the hooks and the menu row and checks device permissions, exactly once
  // ever — guarded by a state marker (provisioning state, not a user
  // setting, hence ~/.local/state rather than ~/.config) so every start
  // after the first costs nothing beyond one small async file read: no
  // process is spawned unless the marker is actually missing. Versioned
  // (setup-v1) so a future change to what setup does can force a re-run by
  // bumping the name.
  //
  // setupMarkerExists also keeps this from racing with the pre-existing
  // menu-row self-heal below: bin/omarchy-legion-rgb-menu-install is
  // idempotent only under *sequential* invocation (a plain grep-then-sed,
  // no locking) — running it twice concurrently can both see the row
  // absent and both insert it, duplicating the entry. `setup` already runs
  // menu-install once as part of a first-ever load (marker absent); the
  // self-heal below only runs on loads *after* the first (marker present).
  // Those two conditions are mutually exclusive by construction, so the
  // script is never invoked from two unsynchronized places in the same
  // load.
  property string setupMarkerPath: (Quickshell.env("HOME") || "") + "/.local/state/omarchy-legion-rgb/setup-v1"
  property bool setupMarkerChecked: false
  property bool setupMarkerExists: false
  property bool setupTriggered: false

  function maybeRunSetup() {
    if (!root.setupMarkerChecked || root.setupMarkerExists || root.setupTriggered) return
    if (!root.pluginBin) return  // wait for the manifest before resolving the tool path
    root.setupTriggered = true
    setupProc.running = true
  }

  FileView {
    id: setupMarkerFile
    path: root.setupMarkerPath
    printErrors: false
    onLoaded: { root.setupMarkerExists = true; root.setupMarkerChecked = true }
    onLoadFailed: { root.setupMarkerExists = false; root.setupMarkerChecked = true }
  }

  onSetupMarkerCheckedChanged: {
    root.maybeRunSetup()
    root.maybeSelfHealMenuRow()
  }

  // Detached from the shell's perspective the moment it starts — `running`
  // just launches it, onExited only reports back, so this never blocks the
  // UI thread the way a synchronous call would.
  Process {
    id: setupProc
    command: ["bash", "-lc", root.tool("omarchy-legion-rgb") + " setup"]
    onExited: function(exitCode) {
      if (exitCode !== 0)
        root.notifyFailure("First-run setup had a problem (exit code " + exitCode + ") — run 'omarchy-legion-rgb setup' to retry")
    }
  }

  // Self-install the menu row into the user's menu extension. The plugin owns
  // its menu entry so it survives core upgrades; keepLoaded mounts this
  // overlay at shell startup, so the row appears as soon as the plugin is
  // enabled. pluginBin is only known once the shell has handed us the
  // manifest, so run this from its change handler rather than
  // Component.onCompleted.
  //
  // Gated on setupMarkerExists (see the comment above setupMarkerPath):
  // this only ever fires on loads after the first, once the marker check
  // has actually confirmed that's the case — never on the same load as
  // `setup`'s own menu-install call.
  property bool menuRowInstalled: false
  function maybeSelfHealMenuRow() {
    if (!root.setupMarkerChecked || !root.setupMarkerExists) return
    if (root.menuRowInstalled || !root.pluginBin) return
    root.menuRowInstalled = true
    Util.execDetached(root.tool("omarchy-legion-rgb-menu-install"))
  }

  onPluginBinChanged: {
    root.maybeRunSetup()
    root.maybeSelfHealMenuRow()
  }

  // Disabling or deleting the plugin destroys this overlay, so take the menu
  // row back out at the same time; enabling re-adds it via onPluginBinChanged.
  // The cleanup runs through the entry script copied into the user config,
  // not this plugin's own bin/, so it survives the plugin being removed.
  Component.onDestruction: {
    var ext = Quickshell.env("OMARCHY_MENU_EXTENSION")
    var dir = ext ? String(ext).replace(/\/[^\/]*$/, "") : Quickshell.env("HOME") + "/.config/omarchy/extensions"
    Util.execDetached(Util.shellQuote(dir + "/omarchy-legion-rgb-menu-entry") + " --remove")
  }
}
