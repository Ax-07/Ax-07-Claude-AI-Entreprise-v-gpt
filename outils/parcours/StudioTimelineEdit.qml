import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 1200
    height: 650
    minimumWidth: 850
    minimumHeight: 470
    visible: true
    color: "#10141c"
    title: "Command HQ | Studio natif — Lot 04A"
    property real scalePx: 90
    readonly property real ticks: 240000
    readonly property int frameTicks: 8000
    property string gestureKind: ""
    property string gestureId: ""
    property var gestureClips: []
    property var snapPoints: []
    property real gestureStartX: 0
    property int gestureAnchor: 0
    property int gestureRaw: 0
    property int gestureShift: 0
    property bool gestureMagnet: true
    property bool gestureMoved: false
    property double gestureStartTime: 0
    property double gestureLastTime: 0
    property int gestureEvents: 0
    property double gestureMaxGap: 0
    property int rulerPreview: -1

    function quantize(value) {
        return Math.max(0, Math.floor((value + frameTicks/2)/frameTicks)*frameTicks)
    }
    function snap(value) {
        let target = quantize(value)
        if (!gestureMagnet) return target
        let nearest = target
        let distance = 3*frameTicks + 1
        for (let i=0; i<snapPoints.length; ++i) {
            let point = snapPoints[i]
            let d = Math.abs(point-target)
            if (d < distance || (d === distance && point < nearest)) {
                nearest = point
                distance = d
            }
        }
        return distance <= 3*frameTicks ? nearest : target
    }
    function beginGesture(kind, cid, x) {
        let rows = editor.rows
        let ids = kind === "move" && editor.selectedIds.indexOf(cid) >= 0 ? editor.selectedIds : [cid]
        let clips = []
        let points = [0, editor.playhead]
        for (let i=0; i<rows.length; ++i) {
            for (let j=0; j<rows[i].clips.length; ++j) {
                let c = rows[i].clips[j]
                if (ids.indexOf(c.id) >= 0)
                    clips.push({id:c.id, start:c.start, duration:c.duration, lane:i,
                                label:c.label, type:rows[i].type})
                else points.push(c.start, c.start+c.duration)
            }
        }
        if (!clips.length) return
        gestureKind = kind
        gestureId = cid
        gestureClips = clips
        snapPoints = points
        gestureStartX = x
        gestureAnchor = kind === "move" ? clips.reduce((n, c) => Math.min(n, c.start), clips[0].start)
                        : clips[0].start + (kind === "right" ? clips[0].duration : 0)
        gestureRaw = kind === "move" ? 0 : gestureAnchor
        gestureShift = 0
        gestureMagnet = magnetBox.checked
        gestureMoved = false
        gestureStartTime = Date.now()
        gestureLastTime = gestureStartTime
        gestureEvents = 0
        gestureMaxGap = 0
    }
    function updateGesture(x) {
        if (!gestureKind) return
        let dx = x-gestureStartX
        if (!gestureMoved && Math.abs(dx) < 3) return
        gestureMoved = true
        let now = Date.now()
        if (gestureEvents > 0) gestureMaxGap = Math.max(gestureMaxGap, now-gestureLastTime)
        gestureLastTime = now
        gestureEvents++
        let delta = Math.round(dx/scalePx*ticks)
        gestureRaw = gestureKind === "move" ? delta : gestureAnchor+delta
        gestureShift = snap(gestureAnchor+delta)-gestureAnchor
    }
    function cancelGesture() {
        gestureKind = ""
        gestureClips = []
        gestureMoved = false
    }
    function finishGesture(x, additive) {
        if (!gestureKind) return
        updateGesture(x)
        let kind = gestureKind, cid = gestureId, raw = gestureRaw, moved = gestureMoved
        let events = gestureEvents, elapsed = Date.now()-gestureStartTime, gap = gestureMaxGap
        cancelGesture()
        if (moved) {
            editor.reportDrag(events, elapsed, gap)
            if (kind === "move") editor.moveClip(cid, raw)
            else editor.trimClip(cid, kind, raw)
        } else if (kind === "move") editor.select(cid, additive)
    }
    function ghostStart(c) {
        return c.start + (gestureKind === "right" ? 0 : gestureShift)
    }
    function ghostDuration(c) {
        return c.duration + (gestureKind === "left" ? -gestureShift : gestureKind === "right" ? gestureShift : 0)
    }
    palette.windowText: "#e5eaf2"
    palette.text: "#e5eaf2"
    palette.buttonText: "#e5eaf2"
    palette.button: "#253044"
    palette.base: "#202938"
    component Tool: Button {
        id: control
        contentItem: Text {
            text: control.text
            color: control.enabled ? "#e5eaf2" : "#8492a8"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 5
            color: control.down ? "#41649e" : "#253044"
            border.color: "#50627e"
        }
    }
    Shortcut { enabled: root.gestureKind === "" && root.rulerPreview < 0; sequence: "Ctrl+Z"; onActivated: if (editor) editor.undo() }
    Shortcut { enabled: root.gestureKind === "" && root.rulerPreview < 0; sequence: "Ctrl+Y"; onActivated: if (editor) editor.redo() }
    Shortcut { enabled: root.gestureKind === "" && root.rulerPreview < 0; sequence: "Delete"; onActivated: if (editor) editor.remove() }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        Label { text: "Studio natif · Timeline interactive"; font.pixelSize: 24; color: "#e5eaf2" }
        Label { text: "Fixtures locales · modèle Command HQ v1 · montage sans moniteur vidéo (04A)"; color: "#a9b9cf" }
        RowLayout {
            Tool { text: "Annuler"; enabled: !!editor && editor.canUndo; onClicked: editor.undo() }
            Tool { text: "Rétablir"; enabled: !!editor && editor.canRedo; onClicked: editor.redo() }
            Tool { text: "Scinder"; enabled: !!editor && editor.selectionCount === 1; onClicked: editor.split() }
            Tool { text: "Supprimer"; enabled: !!editor && editor.selectionCount > 0; onClicked: editor.remove() }
            CheckBox { id: magnetBox; text: "Magnétisme"; checked: true; onToggled: if (editor) editor.snapping(checked) }
            Label { text: "Zoom"; color: "#a9b9cf" }
            Slider { from: 50; to: 200; value: 90; onMoved: root.scalePx = value }
            Item { Layout.fillWidth: true }
            Label { text: editor ? ((root.rulerPreview >= 0 ? root.rulerPreview : editor.playhead) / root.ticks).toFixed(3) + " s" : ""; color: "#e5eaf2" }
        }
        Label { text: "Ctrl + clic : sélection multiple · Glisser : déplacement · Bords : trim · Flèche piste : transfert"; color: "#a9b9cf" }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            Column {
                Layout.preferredWidth: 135
                Layout.fillHeight: true
                Rectangle { width: 135; height: 36; color: "#1a2230" }
                Repeater {
                    model: editor ? editor.rows : []
                    delegate: Rectangle {
                        required property var modelData
                        width: 135; height: 72
                        color: "#1a2230"
                        border.color: "#303d50"
                        Row {
                            anchors.centerIn: parent
                            spacing: 8
                            Label { text: modelData.name; color: "#e5eaf2"; anchors.verticalCenter: parent.verticalCenter }
                            Tool {
                                text: "→"
                                enabled: !!editor && editor.selectionCount === 1
                                onClicked: editor.moveToTrack(modelData.id)
                            }
                        }
                    }
                }
            }
            Flickable {
                id: scroll
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: 12 * root.scalePx
                contentHeight: 324
                clip: true
                interactive: false
                ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AlwaysOn }
                Rectangle {
                    width: scroll.contentWidth; height: 36
                    color: "#202938"
                    Repeater {
                        model: 13
                        delegate: Label {
                            required property int index
                            x: index * root.scalePx + 4
                            y: 8
                            text: index + " s"
                            color: "#a9b9cf"
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        function preview(x) {
                            root.rulerPreview = Math.min(12*root.ticks, root.quantize(Math.round(x/root.scalePx*root.ticks)))
                        }
                        onPressed: function(mouse) { preview(mouse.x) }
                        onPositionChanged: function(mouse) { if (pressed) preview(mouse.x) }
                        onReleased: function(mouse) {
                            preview(mouse.x)
                            editor.seek(root.rulerPreview)
                            root.rulerPreview = -1
                        }
                        onCanceled: root.rulerPreview = -1
                    }
                }
                Repeater {
                    model: editor ? editor.rows : []
                    delegate: Rectangle {
                        id: lane
                        required property var modelData
                        required property int index
                        y: 36 + index * 72
                        width: scroll.contentWidth; height: 72
                        color: index % 2 ? "#202938" : "#19212e"
                        border.color: "#303d50"
                        MouseArea {
                            anchors.fill: parent
                            onClicked: function(mouse) { editor.seek(Math.round(mouse.x / root.scalePx * root.ticks)) }
                        }
                        Repeater {
                            model: lane.modelData.clips
                            delegate: Rectangle {
                                id: clipBox
                                required property var modelData
                                x: modelData.start / root.ticks * root.scalePx
                                width: Math.max(2, modelData.duration / root.ticks * root.scalePx)
                                y: 8; height: 56; radius: 4
                                color: lane.modelData.type === "video" ? "#365f9a" : "#28634f"
                                property bool selected: !!editor && editor.selectedIds.indexOf(modelData.id) >= 0
                                opacity: root.gestureMoved && root.gestureClips.some(c => c.id === modelData.id) ? 0.3 : 1
                                border.width: selected ? 2 : 1
                                border.color: selected ? "#f8c46b" : "#65849f"
                                clip: true
                                Label {
                                    anchors.centerIn: parent
                                    width: Math.max(0, parent.width - 18)
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                    text: clipBox.modelData.label
                                    color: "white"
                                }
                                MouseArea {
                                    id: body
                                    anchors.fill: parent
                                    anchors.leftMargin: Math.min(7, parent.width/3)
                                    anchors.rightMargin: Math.min(7, parent.width/3)
                                    property bool multi
                                    onPressed: function(mouse) {
                                        multi = (mouse.modifiers & Qt.ControlModifier) !== 0
                                        root.beginGesture("move", clipBox.modelData.id, mapToItem(scroll.contentItem, mouse.x, 0).x)
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (pressed) root.updateGesture(mapToItem(scroll.contentItem, mouse.x, 0).x)
                                    }
                                    onReleased: function(mouse) {
                                        root.finishGesture(mapToItem(scroll.contentItem, mouse.x, 0).x, multi)
                                    }
                                    onCanceled: root.cancelGesture()
                                    cursorShape: Qt.SizeAllCursor
                                }
                                Repeater {
                                    model: ["left", "right"]
                                    delegate: Rectangle {
                                        id: grip
                                        required property string modelData
                                        width: Math.min(7, clipBox.width/3)
                                        height: clipBox.height
                                        x: modelData === "left" ? 0 : clipBox.width-width
                                        color: "#a9b9cf"
                                        opacity: 0.8
                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.SizeHorCursor
                                            onPressed: function(mouse) {
                                                root.beginGesture(grip.modelData, clipBox.modelData.id, mapToItem(scroll.contentItem, mouse.x, 0).x)
                                            }
                                            onPositionChanged: function(mouse) {
                                                if (pressed) root.updateGesture(mapToItem(scroll.contentItem, mouse.x, 0).x)
                                            }
                                            onReleased: function(mouse) {
                                                root.finishGesture(mapToItem(scroll.contentItem, mouse.x, 0).x, false)
                                            }
                                            onCanceled: root.cancelGesture()
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Repeater {
                    model: root.gestureClips
                    delegate: Rectangle {
                        required property var modelData
                        visible: root.gestureMoved
                        x: root.ghostStart(modelData)/root.ticks*root.scalePx
                        y: 44 + modelData.lane*72
                        width: Math.max(2, root.ghostDuration(modelData)/root.ticks*root.scalePx)
                        height: 56
                        radius: 4
                        z: 4
                        color: modelData.type === "video" ? "#4879b4" : "#347f65"
                        border.width: 2
                        border.color: root.ghostDuration(modelData) < root.frameTicks ? "#ff808e" : "#f8c46b"
                        opacity: 0.90
                        clip: true
                        Label {
                            anchors.centerIn: parent
                            width: Math.max(0, parent.width-12)
                            text: modelData.label
                            color: "white"
                            horizontalAlignment: Text.AlignHCenter
                            elide: Text.ElideRight
                        }
                    }
                }
                Rectangle {
                    x: editor ? (root.rulerPreview >= 0 ? root.rulerPreview : editor.playhead) / root.ticks * root.scalePx : 0
                    y: 0; width: 2; height: 324; color: "#ff808e"; z: 5
                }
            }
        }
        Label { text: editor ? editor.status : ""; color: "#e5eaf2"; Layout.fillWidth: true; wrapMode: Text.Wrap }
    }
}
