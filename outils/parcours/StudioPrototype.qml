import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 1100
    height: 760
    minimumWidth: 720
    minimumHeight: 540
    visible: true
    title: "Command HQ | Studio natif — POC MLT"
    color: "#10141c"
    palette.window: "#10141c"
    palette.windowText: "#e5eaf2"
    palette.text: "#e5eaf2"
    palette.button: "#253044"
    palette.buttonText: "#e5eaf2"
    palette.highlight: "#789cff"

    component TransportButton: Button {
        id: control
        implicitWidth: Math.max(44, label.implicitWidth + 24)
        implicitHeight: 34
        contentItem: Text {
            id: label
            text: control.text
            color: control.enabled ? "#e5eaf2" : "#8492a8"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 5
            color: control.down ? "#41649e" : control.hovered ? "#35465f" : "#253044"
            border.width: control.visualFocus ? 2 : 1
            border.color: control.visualFocus ? "#a5b4fc" : "#50627e"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Studio natif"; font.pixelSize: 24; font.bold: true; color: "#e5eaf2" }
            Item { Layout.fillWidth: true }
            Label { text: "MLT · Qt Quick · 640 × 360 · 30 i/s"; color: "#a9b9cf" }
        }
        Label { text: "Prototype isolé · deux clips synthétiques · sans audio ni projet réel"; color: "#a9b9cf" }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 12
            Rectangle {
                Layout.preferredWidth: 200
                Layout.fillHeight: true
                color: "#1a2230"
                radius: 8
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    Label { text: "MÉDIATHÈQUE"; font.bold: true; color: "#a9b9cf" }
                    Repeater {
                        model: ["Clip A · mire", "Clip B · mire inversée"]
                        delegate: Rectangle {
                            required property string modelData
                            Layout.fillWidth: true
                            height: 56
                            radius: 5
                            color: "#28364a"
                            Label { anchors.centerIn: parent; text: modelData; color: "#e5eaf2" }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "#1a2230"
                radius: 8
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    Label { text: "MONITEUR PROGRAMME"; font.bold: true; color: "#a9b9cf" }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        color: "#070a10"
                        Image {
                            anchors.fill: parent
                            fillMode: Image.PreserveAspectFit
                            source: studio ? "image://preview/" + studio.revision : ""
                            cache: false
                            asynchronous: false
                        }
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignHCenter
                        TransportButton { text: "|◀"; enabled: !!studio; onClicked: if (studio) studio.seek(0) }
                        TransportButton { text: "−1"; enabled: !!studio; onClicked: if (studio) studio.seek(studio.frameIndex - 1) }
                        TransportButton { text: studio && studio.playing ? "Pause" : "Lecture"; enabled: !!studio; onClicked: if (studio) studio.toggle() }
                        TransportButton { text: "+1"; enabled: !!studio; onClicked: if (studio) studio.seek(studio.frameIndex + 1) }
                        TransportButton { text: "▶|"; enabled: !!studio; onClicked: if (studio) studio.seek(179) }
                        Label { text: studio ? (studio.frameIndex / 30).toFixed(3) + " s  |  #" + studio.frameIndex : "—"; color: "#e5eaf2" }
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 170
            color: "#1a2230"
            radius: 8
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8
                Label { text: "TIMELINE · coupe à l’image 90 (3 s)"; font.bold: true; color: "#a9b9cf" }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "V1"; color: "#a9b9cf"; Layout.preferredWidth: 34 }
                    Rectangle {
                        id: track
                        Layout.fillWidth: true
                        height: 52
                        color: "#252f3d"
                        Rectangle {
                            width: parent.width / 2
                            height: parent.height
                            color: "#365f9a"
                            Label { anchors.centerIn: parent; text: "Clip A · 90 images"; color: "white" }
                        }
                        Rectangle {
                            x: parent.width / 2
                            width: parent.width / 2
                            height: parent.height
                            color: "#73519c"
                            Label { anchors.centerIn: parent; text: "Clip B · 90 images"; color: "white" }
                        }
                        Rectangle {
                            x: Math.min(parent.width - width, (studio ? studio.frameIndex : 0) / 180 * parent.width)
                            width: 2
                            height: parent.height
                            color: "#ff808e"
                        }
                        MouseArea {
                            anchors.fill: parent
                            onPressed: function(mouse) { seekAt(mouse.x) }
                            onPositionChanged: function(mouse) { if (pressed) seekAt(mouse.x) }
                            function seekAt(x) {
                                if (studio && width > 0) studio.seek(Math.max(0, Math.min(179, Math.floor(x / width * 180))))
                            }
                        }
                    }
                }
                Slider {
                    Layout.fillWidth: true
                    from: 0
                    to: 179
                    stepSize: 1
                    value: studio ? studio.frameIndex : 0
                    enabled: !!studio
                    onMoved: if (studio) studio.seek(Math.round(value))
                }
            }
        }
        Label { text: studio ? studio.status : ""; color: "#a9b9cf"; Layout.fillWidth: true; elide: Text.ElideRight }
    }
}
