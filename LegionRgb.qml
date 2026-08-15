import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import qs.Commons
import qs.Ui

// Mode/effect picker overlay for the Legion RGB plugin: a single searchable
// list offering the three static modes (accent, layered, palette) plus one
// row per animated effect. Never talks to the device — every state change
// goes through bin/omarchy-legion-rgb, so the CLI (and the boot/theme hooks
// that call it directly) stays the single writer of the hardware and of
// ~/.config/omarchy/legion-rgb.json.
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
  property string currentEffect: ""
  property string filterText: ""
  property int selectedIndex: 0
  property bool cursorActive: false

  // The three static modes are fixed here — they're not device state, just
  // the picker's own vocabulary. The animated effects are not: that list
  // comes from `omarchy-legion-rgb status` (see statusProc below), which
  // reads it straight off spectrum.ANIMATED_EFFECTS, so this file never
  // keeps a second, driftable copy of the effect names. `effectMeta` below
  // supplies presentation only (label/description) for names the CLI
  // reports — it has no bearing on which effects exist or are selectable.
  property var availableEffects: []

  // Presentation only — human labels and short descriptions for effect
  // names reported by the CLI. An effect name with no entry here still gets
  // its own row (via titleCase()/a generic description in rowsForCurrentState()),
  // so a future addition to spectrum.ANIMATED_EFFECTS shows up in the
  // picker even before this table is updated for it.
  readonly property var effectMeta: ({
    "screw-rainbow": { label: "Screw Rainbow", detail: "Rainbow spiral spinning around the deck" },
    "rainbow-wave":  { label: "Rainbow Wave",  detail: "Rainbow sweeping across the keyboard" },
    "color-change":  { label: "Color Change",  detail: "Steps through the palette one colour at a time" },
    "color-pulse":   { label: "Color Pulse",   detail: "Fades each palette colour in and out" },
    "color-wave":    { label: "Color Wave",    detail: "Palette colours sweeping across the keyboard" },
    "smooth":        { label: "Smooth",        detail: "Smooth cross-fade through the palette" },
    "rain":          { label: "Rain",          detail: "Colour droplets falling across the keys" },
    "ripple":        { label: "Ripple",        detail: "Ripples outward across the keys" },
    "audio-bounce":  { label: "Audio Bounce",  detail: "Unverified — may need an audio source this plugin never configures" },
    "audio-ripple":  { label: "Audio Ripple",  detail: "Unverified — may need an audio source this plugin never configures" },
    "type":          { label: "Type",          detail: "Lights each key as you press it (reactive, not continuously animated)" }
  })

  function titleCase(name) {
    return String(name).split("-").map(function(word) {
      return word.length ? word[0].toUpperCase() + word.slice(1) : word
    }).join(" ")
  }

  // The full row list: the three static modes, then one row per reported
  // animated effect. Selecting a mode row sets that mode; selecting an
  // effect row sets both the effect and the "effect" mode (see setEffect()).
  // There is deliberately no standalone "effect" mode row — the named rows
  // replace it entirely.
  function rowsForCurrentState() {
    var out = [
      { key: "accent",  label: "Accent",  detail: "Everything in the theme accent", kind: "mode" },
      { key: "layered", label: "Layered", detail: "Keys accent, strip muted", kind: "mode" },
      { key: "palette", label: "Palette", detail: "Theme colours across key regions", kind: "mode" }
    ]
    for (var i = 0; i < root.availableEffects.length; i++) {
      var name = root.availableEffects[i]
      var meta = root.effectMeta[name]
      out.push({
        key: name,
        label: meta ? meta.label : root.titleCase(name),
        detail: meta ? meta.detail : "Animated effect",
        kind: "effect"
      })
    }
    return out
  }

  property var filtered: []

  function rowIsCurrent(row) {
    return row.kind === "effect"
      ? (root.currentMode === "effect" && row.key === root.currentEffect)
      : (root.currentMode === row.key)
  }

  // Rebuild the filtered row list from the latest status + filter text.
  // Called after every status refresh and every filter edit — mirrors
  // CursorStyle.qml's rebuildDisplay(), adapted to a list this file builds
  // itself (rowsForCurrentState()) rather than one read line-by-line from a
  // process.
  function rebuildFiltered() {
    var rows = root.rowsForCurrentState()
    var needle = root.filterText.toLowerCase()
    var out = []
    for (var i = 0; i < rows.length; i++) {
      if (!needle || rows[i].label.toLowerCase().indexOf(needle) !== -1)
        out.push(rows[i])
    }
    root.filtered = out

    if (out.length === 0) root.selectedIndex = 0
    else if (root.selectedIndex >= out.length) root.selectedIndex = out.length - 1
    else if (root.selectedIndex < 0) root.selectedIndex = 0
    root.cursorActive = out.length > 0

    Qt.callLater(function() {
      // Guarded with typeof, not just out.length: this can run before
      // resultList exists (confirmed live — the very first status refresh
      // right after the picker's own component finishes loading can beat
      // ListView's own construction) and an unguarded reference would throw
      // a ReferenceError out of the delayed callback.
      if (out.length > 0 && typeof resultList !== "undefined")
        resultList.positionViewAtIndex(root.selectedIndex, ListView.Contain)
    })
  }

  // Moves the cursor onto whichever row reflects the CLI's actual current
  // state (not just "mode" — for mode "effect" that's the effect row, not a
  // mode row, since there is no mode row for "effect" any more).
  function selectCurrentRow() {
    for (var i = 0; i < root.filtered.length; i++) {
      if (root.rowIsCurrent(root.filtered[i])) {
        root.selectedIndex = i
        return
      }
    }
    root.selectedIndex = 0
  }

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
  // Wide enough for the longer effect labels/descriptions and tall enough
  // that a handful of rows are visible before the list needs to scroll —
  // sized like CursorStyle.qml's picker, which faces the same "more rows
  // than fit" problem.
  property int cardWidth: Math.min(Style.space(360), panel.width - Style.gapsOut * 2)
  property int cardHeight: Math.min(Style.space(420), panel.height - Style.gapsOut * 2)
  property int headerHeight: Math.max(Style.space(34), Style.font.title + Style.spacing.controlPaddingY * 2)
  property int searchHeight: Math.max(Style.space(34), Style.font.title + Style.spacing.controlPaddingY * 2)
  property int rowHeight: Math.max(Style.space(46), Style.font.body + Style.spacing.controlPaddingY * 2)

  function open(payloadJson) {
    root.opened = true
    root.filterText = ""
    root.selectedIndex = 0
    root.cursorActive = true
    // Build the row list from whatever's already known (at minimum the
    // three static modes, which need no CLI round-trip) so the picker isn't
    // empty for the one frame before status comes back — reload() below
    // still runs to pick up the effect list and current selection.
    root.rebuildFiltered()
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

  function select(delta) {
    if (root.filtered.length === 0) return
    root.selectedIndex = (root.selectedIndex + delta + root.filtered.length) % root.filtered.length
    root.cursorActive = true
    resultList.positionViewAtIndex(root.selectedIndex, ListView.Contain)
  }

  function setFilter(next) {
    root.filterText = next
    root.selectedIndex = 0
    root.cursorActive = true
    root.rebuildFiltered()
  }

  function activateIndex(index) {
    if (index < 0 || index >= root.filtered.length) return
    var row = root.filtered[index]
    if (row.kind === "effect") root.setEffect(row.key)
    else root.setMode(row.key)
  }

  function setMode(mode) {
    applyProc.targetMode = mode
    applyProc.targetEffect = ""
    applyProc.command = ["bash", "-lc",
      root.tool("omarchy-legion-rgb") + " mode " + Util.shellQuote(mode) + " && " +
      root.tool("omarchy-legion-rgb") + " apply"]
    applyProc.running = true
  }

  // Setting an effect always switches the mode to "effect" too — there is
  // no way to pick a named effect and stay in a static mode, and no
  // standalone "effect" row that would apply whatever effect happened to
  // already be stored (see the class comment above availableEffects).
  function setEffect(effectName) {
    applyProc.targetMode = "effect"
    applyProc.targetEffect = effectName
    applyProc.command = ["bash", "-lc",
      root.tool("omarchy-legion-rgb") + " effect " + Util.shellQuote(effectName) + " && " +
      root.tool("omarchy-legion-rgb") + " mode effect && " +
      root.tool("omarchy-legion-rgb") + " apply"]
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
          if (parsed.mode) root.currentMode = parsed.mode
          if (parsed.effect) root.currentEffect = parsed.effect
          // The effect row list comes from the CLI, not a copy kept here —
          // see the comment on availableEffects above.
          if (Array.isArray(parsed.effects)) root.availableEffects = parsed.effects
          root.rebuildFiltered()
          root.selectCurrentRow()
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
    property string targetMode: ""
    property string targetEffect: ""
    onExited: function(exitCode) {
      if (exitCode !== 0) {
        var what = applyProc.targetEffect
          ? ("effect to " + applyProc.targetEffect)
          : ("mode to " + applyProc.targetMode)
        root.notifyFailure("Failed to set " + what + " (exit code " + exitCode + ")")
        return
      }
      root.currentMode = applyProc.targetMode
      if (applyProc.targetEffect) root.currentEffect = applyProc.targetEffect
      root.selectCurrentRow()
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
            if (root.filterText) root.setFilter("")
            else root.dismiss()
            event.accepted = true
          } else if (Util.editsFilter(event, root.filterText)) {
            root.setFilter(Util.editedFilter(event, root.filterText))
            event.accepted = true
          } else if (event.key === Qt.Key_Up) {
            root.select(-1)
            event.accepted = true
          } else if (event.key === Qt.Key_Down) {
            root.select(1)
            event.accepted = true
          } else if (event.key === Qt.Key_PageUp) {
            root.select(-Math.max(1, Math.floor(resultList.height / root.rowHeight)))
            event.accepted = true
          } else if (event.key === Qt.Key_PageDown) {
            root.select(Math.max(1, Math.floor(resultList.height / root.rowHeight)))
            event.accepted = true
          } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (root.cursorActive) root.activateIndex(root.selectedIndex)
            else if (root.filtered.length > 0) root.cursorActive = true
            event.accepted = true
          } else if (event.text && event.text.length === 1 && event.text.charCodeAt(0) >= 32 && event.text.charCodeAt(0) !== 127) {
            root.setFilter(root.filterText + event.text)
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

        Rectangle {
          width: parent.width
          height: root.searchHeight
          radius: root.cornerRadius
          color: "transparent"

          Text {
            text: root.filterText || "Search modes and effects…"
            color: root.foreground
            opacity: root.filterText ? 1 : 0.58
            font.family: root.fontFamily
            font.pixelSize: Style.font.title
            elide: Text.ElideRight
            anchors.verticalCenter: parent.verticalCenter
            anchors.left: parent.left
            anchors.right: parent.right
          }
        }

        Item {
          width: parent.width
          height: parent.height - root.headerHeight - root.searchHeight - root.contentSpacing * 2

          ListView {
            id: resultList
            anchors.fill: parent
            model: root.filtered
            clip: true
            spacing: Style.space(2)
            boundsBehavior: Flickable.StopAtBounds

            delegate: Rectangle {
              id: rowDelegate
              required property int index
              required property var modelData

              readonly property bool hasCursor: root.cursorActive && index === root.selectedIndex
              readonly property bool isCurrent: root.rowIsCurrent(modelData)

              // ListView.view.width, not parent.width: a ListView delegate's
              // `parent` is only set once the view actually reparents the
              // item, which happens after this binding's first evaluation —
              // parent.width reads null.width on that first pass (a real
              // TypeError, confirmed live: every row rendered at 0 width
              // until something else nudged a re-layout). ListView.view is
              // assigned before delegate bindings run, so it's valid
              // immediately.
              width: ListView.view.width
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
                onContainsMouseChanged: if (containsMouse) {
                  root.cursorActive = true
                  root.selectedIndex = rowDelegate.index
                }
                onClicked: {
                  root.cursorActive = true
                  root.selectedIndex = rowDelegate.index
                  root.activateIndex(rowDelegate.index)
                }
              }
            }
          }

          Column {
            anchors.centerIn: parent
            spacing: Style.space(8)
            visible: root.filtered.length === 0

            Text {
              text: "No matches for “" + root.filterText + "”"
              color: root.foreground
              opacity: 0.7
              font.family: root.fontFamily
              font.pixelSize: Style.font.title
              horizontalAlignment: Text.AlignHCenter
              width: parent.width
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
