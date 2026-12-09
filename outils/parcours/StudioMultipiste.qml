import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    width: 1200
    height: 820
    minimumWidth: 800
    minimumHeight: 620
    visible: true
    color: "#10141c"
    title: "Command HQ | Studio natif — POC 02"
    palette.windowText: "#e5eaf2"
    palette.text: "#e5eaf2"
    palette.buttonText: "#e5eaf2"
    palette.button: "#253044"
    palette.highlight: "#789cff"

    component Transport: Button {
        id: control
        implicitWidth: Math.max(50, label.implicitWidth + 24)
        implicitHeight: 34
        enabled: !!studio && studio.ready
        contentItem: Text {
            id: label
            text: control.text
            color: control.enabled ? "#e5eaf2" : "#8492a8"
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: 5
            color: control.down ? "#41649e" : "#253044"
            border.color: control.visualFocus ? "#a5b4fc" : "#50627e"
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Studio natif · Multipiste"; font.pixelSize: 24; font.bold: true; color: "#e5eaf2" }
            Item { Layout.fillWidth: true }
            Label { text: studio ? studio.mediaMode + " · aperçu 540p / 30 i/s" : "Aperçu 540p / 30 i/s"; color: "#a9b9cf" }
        }
        Label { text: "Fixtures locales · montage fixe · mix PCM préparé par MLT"; color: "#a9b9cf" }
        RowLayout {
            Layout.fillHeight: true
            Layout.fillWidth: true
            Rectangle {
                Layout.preferredWidth: 170
                Layout.fillHeight: true
                color: "#1a2230"
                radius: 8
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 12
                    Label { text: "MÉDIATHÈQUE"; font.bold: true; color: "#a9b9cf" }
                    Repeater {
                        model: ["Vidéo A · mire", "Vidéo B · bleu", "Audio A · 440 Hz", "Audio B · 880 Hz"]
                        delegate: Rectangle {
                            required property string modelData
                            Layout.fillWidth: true
                            height: 45
                            radius: 4
                            color: "#28364a"
                            Label { anchors.centerIn: parent; text: modelData; color: "#e5eaf2" }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
            Rectangle {
                Layout.fillHeight: true
                Layout.fillWidth: true
                radius: 8
                color: "#1a2230"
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
                            source: studio && studio.revision > 0 ? "image://preview/" + studio.revision : ""
                            cache: false
                            asynchronous: false
                        }
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignHCenter
                        Transport { text: "|◀"; onClicked: if (studio) studio.seek(0) }
                        Transport { text: "−1"; onClicked: if (studio) studio.seek(studio.frameIndex - 1) }
                        Transport { text: studio && studio.playing ? "Pause" : "Lecture"; onClicked: if (studio) studio.toggle() }
                        Transport { text: "+1"; onClicked: if (studio) studio.seek(studio.frameIndex + 1) }
                        Transport { text: "▶|"; onClicked: if (studio) studio.seek(179) }
                        Label { text: studio ? (studio.frameIndex / 30).toFixed(3) + " s  |  #" + studio.frameIndex : "—"; color: "#e5eaf2" }
                    }
                }
            }
            Rectangle {
                Layout.preferredWidth: 115
                Layout.fillHeight: true
                color: "#1a2230"
                radius: 8
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    Label { text: "MASTER"; font.bold: true; color: "#a9b9cf" }
                    Label { text: "Crête PCM"; color: "#a9b9cf" }
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.fillHeight: true
                        width: 22
                        color: "#0d141e"
                        Rectangle {
                            anchors.bottom: parent.bottom
                            width: parent.width
                            height: parent.height * (studio ? Math.min(1, studio.peak) : 0)
                            color: "#48b987"
                        }
                    }
                    Label { text: studio && studio.peak > 0 ? (20*Math.log10(studio.peak)).toFixed(1) + " dBFS" : "−∞ dBFS"; color: "#e5eaf2" }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 250
            color: "#1a2230"
            radius: 8
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 4
                Label { text: "TIMELINE · superposition et seconde piste audio de 2 à 4 s"; font.bold: true; color: "#a9b9cf" }
                Repeater {
                    model: [{name:"V2", label:"Superposition", c:"#73519c", short:true},
                            {name:"V1", label:"Mire H.264", c:"#365f9a", short:false},
                            {name:"A2", label:"880 Hz", c:"#28766e", short:true},
                            {name:"A1", label:"440 Hz", c:"#28634f", short:false}]
                    delegate: RowLayout {
                        id: row
                        required property var modelData
                        Layout.fillWidth: true
                        Label { text: row.modelData.name; color: "#a9b9cf"; Layout.preferredWidth: 30 }
                        Rectangle {
                            Layout.fillWidth: true
                            height: 32
                            color: "#252f3d"
                            Rectangle {
                                x: row.modelData.short ? parent.width / 3 : 0
                                width: row.modelData.short ? parent.width / 3 : parent.width
                                height: parent.height
                                color: row.modelData.c
                                Label { anchors.centerIn: parent; text: row.modelData.label; color: "white" }
                            }
                            Rectangle {
                                x: Math.min(parent.width - width, (studio ? studio.frameIndex : 0) / 180 * parent.width)
                                width: 2
                                height: parent.height
                                color: "#ff808e"
                            }
                            MouseArea {
                                anchors.fill: parent
                                enabled: !!studio && studio.ready
                                onPressed: function(mouse) { moveTo(mouse.x) }
                                onPositionChanged: function(mouse) { if (pressed) moveTo(mouse.x) }
                                function moveTo(x) { if (studio && width > 0) studio.seek(Math.floor(x / width * 180)) }
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: "Mix"; color: "#a9b9cf"; Layout.preferredWidth: 30 }
                    Canvas {
                        Layout.fillWidth: true
                        height: 28
                        onWidthChanged: requestPaint()
                        onPaint: {
                            let ctx = getContext("2d")
                            ctx.clearRect(0, 0, width, height)
                            if (!studio) return
                            let peaks = studio.waveform
                            ctx.strokeStyle = "#9ce3be"
                            for (let i=0; i<peaks.length; i++) {
                                let x = i * width / peaks.length
                                let h = peaks[i] * height / 2
                                ctx.beginPath()
                                ctx.moveTo(x, height / 2 - h)
                                ctx.lineTo(x, height / 2 + h)
                                ctx.stroke()
                            }
                        }
                        Component.onCompleted: requestPaint()
                    }
                }
                Slider {
                    Layout.fillWidth: true
                    from: 0
                    to: 179
                    stepSize: 1
                    enabled: !!studio && studio.ready
                    value: studio ? studio.frameIndex : 0
                    onMoved: if (studio) studio.seek(Math.round(value))
                }
            }
        }
        Label { text: studio ? studio.status : ""; color: "#a9b9cf"; Layout.fillWidth: true; elide: Text.ElideRight }
    }
}
