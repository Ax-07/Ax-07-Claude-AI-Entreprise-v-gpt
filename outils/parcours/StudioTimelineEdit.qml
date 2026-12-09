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
    Shortcut { sequence: "Ctrl+Z"; onActivated: if (editor) editor.undo() }
    Shortcut { sequence: "Ctrl+Y"; onActivated: if (editor) editor.redo() }
    Shortcut { sequence: "Delete"; onActivated: if (editor) editor.remove() }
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
            CheckBox { text: "Magnétisme"; checked: true; onToggled: if (editor) editor.snapping(checked) }
            Label { text: "Zoom"; color: "#a9b9cf" }
            Slider { from: 50; to: 200; value: 90; onMoved: root.scalePx = value }
            Item { Layout.fillWidth: true }
            Label { text: editor ? (editor.playhead / root.ticks).toFixed(3) + " s" : ""; color: "#e5eaf2" }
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
                        onPressed: function(mouse) { editor.seek(Math.round(mouse.x / root.scalePx * root.ticks)) }
                        onPositionChanged: function(mouse) { if (pressed) editor.seek(Math.round(mouse.x / root.scalePx * root.ticks)) }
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
                                border.width: modelData.selected ? 2 : 1
                                border.color: modelData.selected ? "#f8c46b" : "#65849f"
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
                                    property real startX
                                    property string cid
                                    property bool multi
                                    onPressed: function(mouse) {
                                        startX = mapToItem(lane, mouse.x, 0).x
                                        cid = clipBox.modelData.id
                                        multi = (mouse.modifiers & Qt.ControlModifier) !== 0
                                    }
                                    onReleased: function(mouse) {
                                        let delta = mapToItem(lane, mouse.x, 0).x - startX
                                        if (Math.abs(delta) < 3) editor.select(cid, multi)
                                        else editor.moveClip(cid, Math.round(delta/root.scalePx*root.ticks))
                                    }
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
                                            onReleased: function(mouse) {
                                                let position = mapToItem(lane, mouse.x, 0).x
                                                editor.trimClip(clipBox.modelData.id, grip.modelData, Math.round(position/root.scalePx*root.ticks))
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Rectangle {
                    x: editor ? editor.playhead / root.ticks * root.scalePx : 0
                    y: 0; width: 2; height: 324; color: "#ff808e"; z: 5
                }
            }
        }
        Label { text: editor ? editor.status : ""; color: "#e5eaf2"; Layout.fillWidth: true; wrapMode: Text.Wrap }
    }
}
