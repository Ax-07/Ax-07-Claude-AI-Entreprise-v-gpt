import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQml.Models
import "AutomationStroke.js" as Stroke

ApplicationWindow {
    id: root
    width: 1200
    height: av ? 890 : 650
    minimumWidth: 950
    property bool inspectorOpen: !!av
    property real preferredMonitorHeight: 286
    readonly property int minimumMonitorHeight: 286
    readonly property int minimumTimelineHeight: 220
    readonly property bool upperVisible: !!av || inspectorOpen
    // Seules les hauteurs intrinsèques des barres fixes entrent dans le calcul.
    // Ne jamais utiliser la hauteur courante du moniteur ou de la timeline.
    readonly property real fixedHeight: 32 + studioTitle.implicitHeight + studioSubtitle.implicitHeight +
        transportBar.implicitHeight + headHelp.implicitHeight + trackBar.implicitHeight +
        editHelp.implicitHeight + statusLine.implicitHeight + (upperVisible ? 9 : 7)*mainLayout.spacing +
        (upperVisible ? 10 : 0)
    readonly property real maximumMonitorHeight: Math.max(minimumMonitorHeight, height-fixedHeight-minimumTimelineHeight)
    readonly property real monitorHeight: Math.max(minimumMonitorHeight, Math.min(preferredMonitorHeight, maximumMonitorHeight))
    minimumHeight: Math.ceil(Math.max(upperVisible ? 780 : 470, fixedHeight + minimumTimelineHeight +
                                      (upperVisible ? minimumMonitorHeight : 0)))
    visible: true
    color: "#10141c"
    title: av ? "Command HQ | Studio natif — Lot 07G.4.4" : editor && editor.automationAvailable ? "Command HQ | Automations — Lot 07C" : "Command HQ | Studio natif — Lot 04A"
    readonly property real horizonTicks: editor ? editor.horizonTicks : 12*240000
    readonly property real horizonSeconds: horizonTicks/ticks
    readonly property int horizonFrames: Math.round(horizonTicks/frameTicks)
    property real requestedScalePx: 90
    property bool fitMode: true
    readonly property real fitScale: Math.max(1, scroll.width/horizonSeconds)
    readonly property real maximumScale: Math.max(900, fitScale)
    readonly property real scalePx: fitMode ? fitScale : Math.max(fitScale, Math.min(maximumScale, requestedScalePx))
    readonly property int rulerMajorFrames: majorStep(scalePx)
    readonly property int rulerMinorFrames: minorStep(scalePx, rulerMajorFrames)

    function majorStep(px) {
        let steps = [1,2,3,5,6,10,15,30,60,90,120,180,360]
        for (let i=0; i<steps.length; ++i)
            if (steps[i]*px/30 >= 82) return steps[i]
        return 360
    }
    function minorStep(px, major) {
        let steps = [1,2,3,5,6,10,15,30,60,90,120,180,360]
        for (let i=0; i<steps.length; ++i)
            if (major%steps[i] === 0 && steps[i]*px/30 >= 8) return steps[i]
        return major
    }
    function rulerLabel(frame) {
        let sec = Math.floor(frame/30)
        let rest = frame%30
        return rest === 0 ? sec+" s" : sec+"s "+(rest<10?"0":"")+rest+"i"
    }
    function setZoom(px) {
        if (!idleGesture) return
        let headLocal = headX-scroll.contentX
        let anchor = headLocal >= 0 && headLocal <= scroll.width ? headLocal : scroll.width/2
        let time = (scroll.contentX+anchor)/scalePx
        let next = Math.max(fitScale, Math.min(maximumScale, px))
        requestedScalePx = next
        fitMode = next <= fitScale+0.001
        scroll.contentX = Math.max(0, Math.min(Math.max(0,horizonSeconds*scalePx-scroll.width),
                                              time*scalePx-anchor))
    }
    readonly property int trackCount: editor ? editor.rows.length : 0
    property bool automationMode: !av && !!editor && editor.automationAvailable
    property bool automationBusy: false
    property bool pencilMode: false
    signal cancelAutomation()
    readonly property int laneHeight: automationMode ? 108 : 72
    readonly property var videoParameters: ["opacity","scale","x","y"]
    readonly property var audioParameters: ["volume","gain_db"]
    readonly property var parameterNames: ({opacity:"Opacité",scale:"Échelle",x:"Position X",y:"Position Y",
                                             volume:"Volume",gain_db:"Gain (dB)"})
    readonly property var parameterBounds: ({opacity:[0,100],scale:[25,200],x:[-100,100],
                                             y:[-100,100],volume:[0,100],gain_db:[-24,12]})
    readonly property var parameterDefaults: ({opacity:100,scale:100,x:0,y:0,volume:100,gain_db:0})
    readonly property int timelineHeight: 36 + laneHeight*trackCount
    readonly property bool idleGesture: gestureKind === "" && rulerPreview < 0 && !exportDialog.visible && !proposalDialog.visible && !agentDialog.visible && !agentTransportDialog.visible && !agentTaskDialog.visible && !renameDialog.visible && !monitorCanvas.dragging && !clipMenu.visible && !envelopeMenu.visible && !automationBusy
    readonly property real ticks: 240000
    readonly property int frameTicks: 8000
    property string gestureKind: ""
    property string gestureId: ""
    property var gestureClips: []
    property var snapPoints: []
    property real gestureStartX: 0
    property real gestureStartY: 0
    property int gestureLane: -1
    property string gestureDestination: ""
    property string gestureError: ""
    property bool gestureOverwrite: false
    property bool gestureCopy: false
    property int gestureOverlapCount: 0
    property var gestureRows: []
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
    property real headPointerX: 0
    property real headGrabOffset: 0
    property bool headHasMoved: false
    readonly property int displayedHead: rulerPreview >= 0 ? rulerPreview : (editor ? editor.playhead : 0)
    readonly property real headX: displayedHead / ticks * scalePx

    function headAt(viewportX) {
        return Math.min(horizonTicks, quantize(Math.round((viewportX+scroll.contentX-headGrabOffset)/scalePx*ticks)))
    }
    function beginHead(viewportX, preserveOffset) {
        if (!editor || !idleGesture) return
        root.contentItem.forceActiveFocus()
        headGrabOffset = preserveOffset ? viewportX+scroll.contentX-headX : 0
        headPointerX = viewportX
        headHasMoved = false
        rulerPreview = headAt(viewportX)
        editor.beginScrub(rulerPreview)
    }
    function updateHead(viewportX) {
        if (rulerPreview < 0) return
        if (Math.abs(viewportX-headPointerX) > 0.1) headHasMoved = true
        headPointerX = viewportX
        let next = headAt(viewportX)
        if (next !== rulerPreview) {
            rulerPreview = next
            editor.previewScrub(next)
        }
    }
    function endHead(viewportX) {
        if (rulerPreview < 0) return
        updateHead(viewportX)
        let position = rulerPreview
        editor.seek(position)
        rulerPreview = -1
    }
    function cancelHead() {
        if (rulerPreview >= 0 && editor) editor.cancelScrub()
        rulerPreview = -1
    }
    function stepHead(delta) {
        if (!editor || !idleGesture) return
        editor.seek(editor.playhead+delta)
        let x = editor.playhead/ticks*scalePx
        if (x < scroll.contentX)
            scroll.contentX = x
        else if (x > scroll.contentX+scroll.width-16)
            scroll.contentX = Math.min(Math.max(0, scroll.contentWidth-scroll.width),
                                       Math.max(0, x-scroll.width+16))
    }
    Timer {
        interval: 16
        repeat: true
        running: root.rulerPreview >= 0 && root.headHasMoved
        onTriggered: {
            let edge = 28
            let speed = root.headPointerX < edge ? -Math.min(16, (edge-root.headPointerX)/2)
                        : root.headPointerX > scroll.width-edge ? Math.min(16, (root.headPointerX-scroll.width+edge)/2) : 0
            let nextX = Math.max(0, Math.min(Math.max(0, scroll.contentWidth-scroll.width), scroll.contentX+speed))
            if (nextX !== scroll.contentX) {
                scroll.contentX = nextX
                root.updateHead(root.headPointerX)
            }
        }
    }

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
    function beginGesture(kind, cid, x, y, copy) {
        if (!idleGesture) return
        root.contentItem.forceActiveFocus()
        editor.pausePreview()
        let rows = editor.rows
        let ids = kind === "move" && editor.selectedIds.indexOf(cid) >= 0 ? editor.selectedIds : [cid]
        copy = kind === "move" && !!copy
        let clips = []
        let points = [0, editor.playhead]
        for (let i=0; i<rows.length; ++i) {
            for (let j=0; j<rows[i].clips.length; ++j) {
                let c = rows[i].clips[j]
                if (ids.indexOf(c.id) >= 0)
                    clips.push({id:c.id, start:c.start, duration:c.duration, lane:i,
                                label:c.label, type:rows[i].type})
                if (copy || ids.indexOf(c.id) < 0) points.push(c.start, c.start+c.duration)
            }
        }
        if (!clips.length) return
        for (let c of clips) {
            if (rows[c.lane].locked) return
        }
        gestureKind = kind
        gestureId = cid
        gestureClips = clips
        snapPoints = points
        gestureStartX = x
        gestureStartY = y
        gestureRows = rows
        gestureLane = clips[0].lane
        gestureDestination = ""
        gestureError = ""
        gestureOverlapCount = 0
        gestureCopy = copy
        gestureOverwrite = kind === "move" && (copy || clips.length === 1) && overwriteBox.checked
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
    function updateGesture(x, y) {
        if (!gestureKind) return
        let dx = x-gestureStartX
        let dy = y-gestureStartY
        if (!gestureMoved && Math.abs(dx) < 3 && (gestureKind !== "move" || Math.abs(dy) < 3)) return
        gestureMoved = true
        let now = Date.now()
        if (gestureEvents > 0) gestureMaxGap = Math.max(gestureMaxGap, now-gestureLastTime)
        gestureLastTime = now
        gestureEvents++
        let delta = Math.round(dx/scalePx*ticks)
        gestureRaw = gestureKind === "move" ? delta : gestureAnchor+delta
        gestureShift = gestureKind === "move" && delta === 0 ? 0 : snap(gestureAnchor+delta)-gestureAnchor
        gestureError = ""
        gestureOverlapCount = 0
        if (gestureKind === "move") {
            let single = gestureClips.length === 1
            let target = Math.floor((y-36)/laneHeight)
            gestureLane = single ? Math.max(0, Math.min(gestureRows.length-1, target)) : gestureClips[0].lane
            gestureDestination = ""
            if (single) {
                if (target < 0 || target >= gestureRows.length) {
                    gestureError = "Déposer sur une piste"
                    return
                }
                let row = gestureRows[target]
                let clip = gestureClips[0]
                if (target !== clip.lane) gestureDestination = row.id
                if (row.locked) gestureError = "Piste verrouillée"
                else if (row.type !== clip.type) gestureError = "Piste incompatible"
            }
            if (gestureError) return
            let ids = gestureClips.map(c => c.id)
            for (let c of gestureClips) {
                let row = gestureRows[single ? gestureLane : c.lane]
                let start = c.start+gestureShift
                let end = start+c.duration
                if (start < 0 || end > horizonTicks) {
                    gestureError = "Montage hors limites"
                    return
                }
                let overlaps = row.clips.filter(o => (gestureCopy || ids.indexOf(o.id) < 0) &&
                                                start < o.start+o.duration && o.start < end)
                if (gestureCopy && overlaps.some(o => ids.indexOf(o.id) >= 0)) {
                    gestureError = "La copie recouvrirait son original"
                    return
                }
                if (overlaps.length) {
                    if (!gestureOverwrite) {
                        gestureError = "Chevauchement sur cette piste"
                        return
                    }
                    gestureOverlapCount += overlaps.length
                }
            }
        }
    }
    function cancelGesture() {
        gestureKind = ""
        gestureClips = []
        gestureRows = []
        gestureDestination = ""
        gestureError = ""
        gestureOverlapCount = 0
        gestureOverwrite = false
        gestureCopy = false
        gestureMoved = false
    }
    function finishGesture(x, y, additive) {
        if (!gestureKind) return
        updateGesture(x, y)
        let kind = gestureKind, cid = gestureId, raw = gestureRaw, moved = gestureMoved
        let destination = gestureDestination, error = gestureError, overwrite = gestureOverwrite, copy = gestureCopy
        let events = gestureEvents, elapsed = Date.now()-gestureStartTime, gap = gestureMaxGap
        cancelGesture()
        if (moved) {
            editor.reportDrag(events, elapsed, gap)
            if (kind === "move") {
                if (error) editor.rejectDrop(error)
                else if (copy) editor.copyDrop(cid, raw, destination, overwrite)
                else editor.dropClip(cid, raw, destination, overwrite)
            } else editor.trimClip(cid, kind, raw)
        } else if (kind === "move") editor.select(cid, additive)
    }
    function coveredInterval(clip, lane) {
        if (!gestureMoved || !gestureOverwrite || gestureError || gestureLane !== lane ||
            gestureClips.length !== 1 || gestureClips[0].id === clip.id)
            return [0, 0]
        let incoming = gestureClips[0]
        let start = incoming.start+gestureShift
        let a = Math.max(clip.start, start)
        let b = Math.min(clip.start+clip.duration, start+incoming.duration)
        return b > a ? [a-clip.start, b-a] : [0, 0]
    }
    function ghostLane(c) {
        return gestureKind === "move" && gestureClips.length === 1 ? gestureLane : c.lane
    }
    function ghostStart(c) {
        return c.start + (gestureKind === "right" ? 0 : gestureShift)
    }
    function ghostDuration(c) {
        return c.duration + (gestureKind === "left" ? -gestureShift : gestureKind === "right" ? gestureShift : 0)
    }
    palette.window: "#1a2230"
    palette.windowText: "#e5eaf2"
    palette.text: "#e5eaf2"
    palette.buttonText: "#e5eaf2"
    palette.button: "#253044"
    palette.base: "#202938"
    palette.highlight: "#36547a"
    palette.highlightedText: "#ffffff"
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
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText; sequence: "Ctrl+Z"; onActivated: if (editor) editor.undo() }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText; sequence: "Ctrl+Y"; onActivated: if (editor) editor.redo() }
    Shortcut { enabled: root.idleGesture && !root.automationMode && !inspectorPanel.editingText; sequence: "Delete"; onActivated: if (editor) editor.remove() }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !!editor && editor.selectionCount > 0; sequence: "Ctrl+C"; onActivated: editor.copySelection() }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !!editor && editor.selectionCount > 0; sequence: "Ctrl+X"; onActivated: editor.cutSelection() }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !!editor && editor.canPaste; sequence: "Ctrl+V"; onActivated: editor.pasteSelection("", overwriteBox.checked) }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !!editor && editor.selectionCount > 0; sequence: "Ctrl+D"; onActivated: editor.duplicateSelection(overwriteBox.checked) }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !!editor && editor.canPasteProperties && editor.selectionCount > 0; sequence: "Ctrl+Shift+V"; onActivated: editor.pasteProperties() }
    component ClipEnvelope: Item {
        id: env
        required property var clipData
        required property string parameter
        required property bool locked
        readonly property var bounds: root.parameterBounds[parameter] || [0,100]
        readonly property var saved: (clipData.automation || ({}))[parameter] || null
        readonly property int staticValue: Math.round(((clipData.effects || ({}))[parameter] === undefined ?
            root.parameterDefaults[parameter] : clipData.effects[parameter])*1000)
        property var draft: null
        property int activePoint: -1
        property string activeControl: ""
        readonly property var handles: Stroke.controlHandles(points,interpolation)
        property int expectedRevision: -1
        property bool livePreview: false
        property bool drawing: false
        property var stroke: []
        property var lastSample: null
        readonly property var pencilGrid: Stroke.grid(clipData.duration,root.frameTicks)
        property bool moved: false
        property real pressX: 0
        property real pressY: 0
        readonly property var points: draft !== null ? draft : (saved ? saved.points : [])
        readonly property string interpolation: saved ? saved.interpolation : "linear"
        function clonePoints() {
            return Stroke.convertPoints(points,interpolation,interpolation)
        }
        function px(offset) { return 5+Math.max(1,plot.width-10)*offset/clipData.duration }
        function py(value) {
            return 5+Math.max(1,plot.height-10)*(1-(value/1000-bounds[0])/(bounds[1]-bounds[0]))
        }
        function at(x,y) {
            let offset = Math.max(0,Math.min(clipData.duration,
                Math.round((x-5)/Math.max(1,plot.width-10)*clipData.duration/root.frameTicks)*root.frameTicks))
            let value = Math.max(bounds[0]*1000,Math.min(bounds[1]*1000,
                Math.round((bounds[1]-(y-5)/Math.max(1,plot.height-10)*(bounds[1]-bounds[0]))*1000)))
            return {offset:offset,value:value}
        }
        function nearest(x,y) {
            let best = -1, distance = 9*9
            for (let i=0; i<points.length; ++i) {
                let dx = x-px(points[i].offset), dy = y-py(points[i].value)
                let n = dx*dx+dy*dy
                if (n <= distance) { distance=n; best=i }
            }
            return best
        }
        function nearestControl(x,y) {
            let best=null, distance=7*7
            for(let i=0;i<handles.length;i++){
                let h=handles[i],dx=x-px(h.offset),dy=y-py(h.value),n=dx*dx+dy*dy
                if(n<=distance){distance=n;best=h}
            }
            return best
        }
        function commit(values, mode, revision) {
            editor.setEnvelope(clipData.id,parameter,JSON.stringify(values.length ?
                {interpolation:mode,points:values} : null),revision)
        }
        function previewDraft() {
            if (livePreview && points.length && points.length <= 64)
                editor.previewEnvelope(clipData.id,parameter,
                    JSON.stringify({interpolation:interpolation,points:points}))
        }
        function paintAt(x,y) {
            let result=Stroke.extendStroke(stroke,lastSample,at(x,y),pencilGrid)
            stroke=result.points
            lastSample=result.last
            draft=Stroke.mergeStroke(saved ? saved.points : [],stroke,interpolation,
                                      staticValue,clipData.duration,root.frameTicks)
            previewDraft()
        }
        function cancel() {
            if (activePoint < 0 && !drawing) return
            activePoint = -1
            activeControl = ""
            drawing = false
            stroke = []
            lastSample = null
            draft = null
            if (livePreview) editor.endEnvelopePreview()
            livePreview = false
            root.automationBusy = false
        }
        Connections {
            target: root
            function onCancelAutomation() { env.cancel() }
        }
        Component.onDestruction: {
            if (activePoint >= 0 || drawing) {
                if (livePreview && editor) editor.endEnvelopePreview()
                root.automationBusy = false
            }
        }
        Label {
            x: 5; y: 2; width: Math.max(0,parent.width-10)
            text: env.clipData.label+" · "+root.parameterNames[env.parameter]+(env.saved ? " ●" : "")+
                  (env.interpolation === "hold" ? " · Paliers" : env.interpolation === "bezier" ? " · Bézier" : env.interpolation === "mixed" ? " · Mixte" : "")
            color: "#e5eaf2"; font.pixelSize: 11; elide: Text.ElideRight
        }
        Canvas {
            id: plot
            x: 0; y: 19; width: parent.width; height: Math.max(1,parent.height-y)
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                let ctx = getContext("2d")
                ctx.clearRect(0,0,width,height)
                ctx.strokeStyle = "rgba(255,255,255,0.14)"
                ctx.lineWidth = 1
                for (let i=0; i<=4; ++i) {
                    let y = 5+(height-10)*i/4
                    ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(width,y); ctx.stroke()
                }
                if (root.pencilMode) {
                    ctx.strokeStyle = "rgba(255,255,255,0.12)"
                    for (let i=0;i<env.pencilGrid.length;++i) {
                        let x=env.px(env.pencilGrid[i])
                        ctx.beginPath(); ctx.moveTo(x,0); ctx.lineTo(x,height); ctx.stroke()
                    }
                }
                let pts = env.points
                ctx.strokeStyle = pts.length>64 ? "#ff808e" : env.locked ? "#a9b9cf" : "#ffb05e"
                ctx.lineWidth = 2
                ctx.beginPath()
                if (!pts.length) {
                    ctx.moveTo(0,env.py(env.staticValue)); ctx.lineTo(width,env.py(env.staticValue))
                } else {
                    ctx.moveTo(0,env.py(pts[0].value))
                    for (let i=0; i<pts.length; ++i) {
                        let x=env.px(pts[i].offset), y=env.py(pts[i].value)
                        let mode=i ? Stroke.segmentMode(pts,env.interpolation,i-1) : "linear"
                        if (i && mode === "bezier") {
                            let a=pts[i-1], b=pts[i], span=b.offset-a.offset
                            ctx.bezierCurveTo(env.px(a.offset+span*Stroke.handleTime(a,"out_time")/Stroke.HANDLE_UNIT),env.py(a.out_value),
                                env.px(b.offset-span*Stroke.handleTime(b,"in_time")/Stroke.HANDLE_UNIT),env.py(b.in_value),x,y)
                        } else {
                            if (i && mode === "hold") ctx.lineTo(x,env.py(pts[i-1].value))
                            ctx.lineTo(x,y)
                        }
                    }
                    ctx.lineTo(width,env.py(pts[pts.length-1].value))
                }
                ctx.stroke()
                if(env.handles.length) {
                    for(let i=0;i<env.handles.length;i++){
                        let h=env.handles[i], p=pts[h.index]
                        let x=env.px(h.offset),y=env.py(h.value)
                        ctx.strokeStyle="#59e5ca";ctx.lineWidth=1
                        ctx.beginPath();ctx.moveTo(env.px(p.offset),env.py(p.value));ctx.lineTo(x,y);ctx.stroke()
                        ctx.fillStyle=env.activePoint===h.index&&env.activeControl===h.key?"#ffffff":"#59e5ca"
                        ctx.fillRect(x-3,y-3,6,6)
                    }
                }
                for (let i=0; i<pts.length; ++i) {
                    ctx.fillStyle = i===env.activePoint ? "#ffffff" : "#ffb05e"
                    ctx.beginPath(); ctx.arc(env.px(pts[i].offset),env.py(pts[i].value),4,0,Math.PI*2); ctx.fill()
                }
            }
        }
        Connections {
            target: root
            function onPencilModeChanged() { plot.requestPaint() }
        }
        onPointsChanged: if (plot) plot.requestPaint()
        onStaticValueChanged: if (plot) plot.requestPaint()
        onBoundsChanged: if (plot) plot.requestPaint()
        onInterpolationChanged: if (plot) plot.requestPaint()
        onActivePointChanged: if (plot) plot.requestPaint()
        onActiveControlChanged: if (plot) plot.requestPaint()
        MouseArea {
            id: automationArea
            objectName: "automationArea_"+env.clipData.id
            anchors.fill: plot
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            hoverEnabled: true
            cursorShape: env.locked ? Qt.ForbiddenCursor : Qt.CrossCursor
            onPressed: function(mouse) {
                if (!root.idleGesture) return
                root.contentItem.forceActiveFocus()
                editor.select(env.clipData.id,false)
                if (env.locked || mouse.button !== Qt.LeftButton) return
                if (root.pencilMode) {
                    if(env.interpolation==="bezier" || env.interpolation==="mixed") {
                        editor.rejectDrop("Courbe Bézier/mixte : utiliser les points ou choisir Linéaire avant le crayon")
                        return
                    }
                    editor.pausePreview()
                    env.expectedRevision = editor.revision
                    env.livePreview = editor.beginEnvelopePreview(env.clipData.id,env.parameter)
                    env.stroke=[]
                    env.lastSample=null
                    env.drawing=true
                    root.automationBusy=true
                    env.paintAt(mouse.x,mouse.y)
                    return
                }
                let index = env.nearest(mouse.x,mouse.y)
                let handle = index<0 ? env.nearestControl(mouse.x,mouse.y) : null
                if (index < 0 && !handle) return
                env.draft = env.clonePoints()
                env.activeControl = handle ? handle.key : ""
                env.activePoint = handle ? handle.index : index
                env.expectedRevision = editor.revision
                editor.pausePreview()
                env.livePreview = editor.beginEnvelopePreview(env.clipData.id,env.parameter)
                env.moved = false
                env.pressX = mouse.x; env.pressY = mouse.y
                root.automationBusy = true
            }
            onPositionChanged: function(mouse) {
                if (!pressed) return
                if (env.drawing) { env.paintAt(mouse.x,mouse.y); return }
                if (env.activePoint < 0) return
                if (!env.moved && Math.abs(mouse.x-env.pressX)<3 && Math.abs(mouse.y-env.pressY)<3) return
                env.moved = true
                let values=env.clonePoints(), i=env.activePoint, point=env.at(mouse.x,mouse.y)
                let lo=i ? values[i-1].offset+root.frameTicks : 0
                let hi=i+1<values.length ? values[i+1].offset-root.frameTicks : env.clipData.duration
                point.offset=Math.max(lo,Math.min(hi,point.offset))
                if(env.activeControl) {
                    let offset=(mouse.x-5)/Math.max(1,plot.width-10)*env.clipData.duration
                    Stroke.moveControl(values,i,env.activeControl,offset,point.value,
                                       (mouse.modifiers & Qt.ShiftModifier)!==0)
                }
                else values[i]=Stroke.movePoint(values[i],point,env.interpolation,
                                                env.bounds[0]*1000,env.bounds[1]*1000)
                env.draft=values
                env.previewDraft()
            }
            onReleased: function(mouse) {
                if (env.drawing) {
                    env.paintAt(mouse.x,mouse.y)
                    let values=env.clonePoints(), mode=env.interpolation, rev=env.expectedRevision
                    env.cancel()
                    if (values.length>64) editor.rejectDrop("64 points maximum : réduire l'enveloppe avant de dessiner")
                    else env.commit(values,mode,rev)
                    return
                }
                if (env.activePoint<0) return
                let values=env.clonePoints(), changed=env.moved, rev=env.expectedRevision, mode=env.interpolation
                env.cancel()
                if (changed) env.commit(values,mode,rev)
            }
            onCanceled: env.cancel()
            onDoubleClicked: function(mouse) {
                if (root.pencilMode || env.locked || mouse.button !== Qt.LeftButton) return
                env.cancel()
                if (!root.idleGesture) return
                let point=env.at(mouse.x,mouse.y), values=env.clonePoints()
                let index=values.findIndex(p=>p.offset===point.offset)
                if (index>=0) values[index]=Stroke.movePoint(values[index],point,env.interpolation,
                                                              env.bounds[0]*1000,env.bounds[1]*1000)
                else if (values.length<64) values.push(Stroke.newPoint(values,env.interpolation,point))
                else { editor.rejectDrop("64 points maximum par enveloppe"); return }
                values.sort((a,b)=>a.offset-b.offset)
                env.commit(Stroke.constrainHandles(values,env.interpolation),env.interpolation,editor.revision)
            }
            onClicked: function(mouse) {
                if (env.locked || mouse.button!==Qt.RightButton || !root.idleGesture) return
                envelopeMenu.openFor(env.clipData.id,env.parameter,env.clonePoints(),
                                     env.interpolation,env.nearest(mouse.x,mouse.y),editor.revision,
                                     Stroke.segmentAt(env.points,(mouse.x-5)/Math.max(1,plot.width-10)*env.clipData.duration))
            }
        }
        Label {
            visible: env.activePoint>=0 || env.drawing
            x: 5; y: 19
            text: env.drawing ? (env.points.length>64 ? "Limite : 64 points" :
                  "Crayon · "+env.points.length+" points") : env.activePoint>=0 ? (env.points[env.activePoint].offset/root.ticks).toFixed(3)+" s · "+
                  (env.points[env.activePoint][env.activeControl || "value"]/1000).toFixed(1) : ""
            color: "#ffffff"; font.pixelSize: 11
        }
    }

    component DarkMenuItem: MenuItem {
        id: menuControl
        property string keyHint: ""
        implicitHeight: 34
        leftPadding: 12
        rightPadding: 12
        opacity: 1
        contentItem: RowLayout {
            spacing: 20
            Text {
                Layout.fillWidth: true
                text: menuControl.text
                font.pixelSize: 13
                color: menuControl.enabled ? "#e5eaf2" : "#8998ad"
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            Text {
                visible: menuControl.keyHint !== ""
                text: menuControl.keyHint
                font.pixelSize: 12
                color: menuControl.enabled ? "#b9c9df" : "#8998ad"
                verticalAlignment: Text.AlignVCenter
            }
        }
        background: Rectangle {
            radius: 4
            color: menuControl.enabled && (menuControl.highlighted || menuControl.hovered || menuControl.down)
                   ? "#36547a" : "transparent"
        }
    }
    Menu {
        id: envelopeMenu
        objectName: "automationContextMenu"
        popupType: Popup.Item
        width: 320
        padding: 5
        spacing: 2
        background: Rectangle { radius: 7; color: "#202938"; border.color: "#50627e" }
        property string cid: ""
        property string parameter: ""
        property var points: []
        property string mode: "linear"
        property int hit: -1
        property int segmentIndex: -1
        readonly property string currentSegment: segmentIndex>=0 && segmentIndex<points.length-1 ?
            Stroke.segmentMode(points,mode,segmentIndex) : ""
        property int revision: -1
        function openFor(id,param,values,interpolation,index,rev,segment) {
            cid=id; parameter=param; points=values; mode=interpolation; hit=index; revision=rev; segmentIndex=segment
            popup()
        }
        function apply(values, interpolation) {
            editor.setEnvelope(cid,parameter,JSON.stringify(values.length ?
                {interpolation:interpolation,points:Stroke.constrainHandles(Stroke.convertPoints(values,interpolation,mode),interpolation)} : null),revision)
        }
        function applySegment(target) {
            let values=Stroke.changeSegment(points,mode,segmentIndex,target)
            if(values) editor.setEnvelope(cid,parameter,JSON.stringify({interpolation:"mixed",points:values}),revision)
        }
        DarkMenuItem {
            text: envelopeMenu.currentSegment === "" ? "Clic entre deux points : modifier un segment" :
                "Segment "+(envelopeMenu.segmentIndex+1)+" · "+
                (envelopeMenu.currentSegment==="hold" ? "paliers" :
                 envelopeMenu.currentSegment==="bezier" ? "Bézier" : "linéaire")
            enabled: false
        }
        // Un élément masqué peut garder sa place dans le modèle interne de Menu.
        // Insérer/retirer les commandes au lieu de modifier visible.
        Instantiator {
            model: envelopeMenu.currentSegment !== "" ? 3 : 0
            delegate: DarkMenuItem {
                required property int index
                readonly property string target: ["linear","hold","bezier"][index]
                objectName: ["segmentLinear","segmentHold","segmentBezier"][index]
                text: (target===envelopeMenu.currentSegment ? "✓  " : "")+
                      ["Segment : linéaire","Segment : par paliers","Segment : Bézier"][index]
                enabled: target!==envelopeMenu.currentSegment
                onTriggered: envelopeMenu.applySegment(target)
            }
            onObjectAdded: (index, object) => envelopeMenu.insertItem(index+1, object)
            onObjectRemoved: (index, object) => envelopeMenu.removeItem(object)
        }
        MenuSeparator { contentItem: Rectangle { implicitHeight: 1; color: "#50627e" } }
        DarkMenuItem { text: (envelopeMenu.mode==="linear" ? "✓  " : "")+"Toute la courbe : linéaire"
            enabled: envelopeMenu.points.length>0 && envelopeMenu.mode!=="linear"
            onTriggered: envelopeMenu.apply(envelopeMenu.points,"linear") }
        DarkMenuItem { objectName: "envelopeHold"; text: (envelopeMenu.mode==="hold" ? "✓  " : "")+"Toute la courbe : paliers"
            enabled: envelopeMenu.points.length>0 && envelopeMenu.mode!=="hold"
            onTriggered: envelopeMenu.apply(envelopeMenu.points,"hold") }
        DarkMenuItem { text: (envelopeMenu.mode==="bezier" ? "✓  " : "")+"Toute la courbe : Bézier"
            objectName: "envelopeBezier"
            enabled: envelopeMenu.points.length>1 && envelopeMenu.mode!=="bezier"
            onTriggered: envelopeMenu.apply(envelopeMenu.points,"bezier") }
        DarkMenuItem { text: "Supprimer le point"; enabled: envelopeMenu.hit>=0
            onTriggered: {
                let values=envelopeMenu.points.slice()
                values.splice(envelopeMenu.hit,1)
                envelopeMenu.apply(values,envelopeMenu.mode)
            } }
        DarkMenuItem { text: "Effacer l'enveloppe"; enabled: envelopeMenu.points.length>0
            onTriggered: envelopeMenu.apply([],envelopeMenu.mode) }
    }
    Menu {
        id: clipMenu
        // Explicit item popup and colors: do not inherit Windows' light popup background.
        popupType: Popup.Item
        width: 340
        padding: 5
        spacing: 2
        palette.window: "#202938"
        palette.base: "#202938"
        palette.text: "#e5eaf2"
        palette.windowText: "#e5eaf2"
        palette.button: "#253044"
        palette.buttonText: "#e5eaf2"
        palette.highlight: "#36547a"
        palette.highlightedText: "#ffffff"
        background: Rectangle {
            color: "#202938"
            border.color: "#50627e"
            border.width: 1
            radius: 7
        }
        property string targetTrack: ""
        function openOn(tid) {
            targetTrack = tid
            popup()
        }
        DarkMenuItem { text: "Copier"; keyHint: "Ctrl+C"; enabled: !!editor && editor.selectionCount > 0; onTriggered: editor.copySelection() }
        DarkMenuItem { text: "Couper"; keyHint: "Ctrl+X"; enabled: !!editor && editor.selectionCount > 0; onTriggered: editor.cutSelection() }
        DarkMenuItem { text: "Coller à la tête"; keyHint: "Ctrl+V"; enabled: !!editor && editor.canPaste; onTriggered: editor.pasteSelection("", overwriteBox.checked) }
        DarkMenuItem { text: "Coller à la tête sur cette piste"; enabled: !!editor && editor.canPaste && !!clipMenu.targetTrack; onTriggered: editor.pasteSelection(clipMenu.targetTrack, overwriteBox.checked) }
        DarkMenuItem { text: "Dupliquer"; keyHint: "Ctrl+D"; enabled: !!editor && editor.selectionCount > 0; onTriggered: editor.duplicateSelection(overwriteBox.checked) }
        DarkMenuItem { text: "Coller les propriétés"; keyHint: "Ctrl+Shift+V"; enabled: !!editor && editor.canPasteProperties && editor.selectionCount > 0; onTriggered: editor.pasteProperties() }
        MenuSeparator {
            implicitHeight: 9
            leftPadding: 7
            rightPadding: 7
            topPadding: 4
            bottomPadding: 4
            contentItem: Rectangle {
                implicitHeight: 1
                color: "#50627e"
            }
        }
        DarkMenuItem { text: "Scinder"; enabled: !!editor && editor.selectionCount === 1; onTriggered: editor.split() }
        DarkMenuItem { text: "Supprimer"; enabled: !!editor && editor.selectionCount > 0; onTriggered: editor.remove() }
    }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !zoomSlider.activeFocus; sequence: "Left"; onActivated: root.stepHead(-root.frameTicks) }
    Shortcut { enabled: root.idleGesture && !inspectorPanel.editingText && !zoomSlider.activeFocus; sequence: "Right"; onActivated: root.stepHead(root.frameTicks) }
    Shortcut { enabled: root.rulerPreview >= 0; sequence: "Escape"; onActivated: root.cancelHead() }
    Shortcut { enabled: root.gestureKind !== ""; sequence: "Escape"; onActivated: root.cancelGesture() }
    Shortcut { enabled: monitorCanvas.dragging; sequence: "Escape"; onActivated: monitorCanvas.cancel() }
    Shortcut { enabled: root.automationBusy; sequence: "Escape"; onActivated: root.cancelAutomation() }
    Shortcut { enabled: !!editor && editor.automationAvailable && root.idleGesture &&
                        !inspectorPanel.editingText && !videoParam.activeFocus && !audioParam.activeFocus;
               sequence: "A"; onActivated: root.automationMode = !root.automationMode }
    Shortcut { enabled: root.automationMode && root.idleGesture && !inspectorPanel.editingText &&
                        !videoParam.activeFocus && !audioParam.activeFocus;
               sequence: "B"; onActivated: root.pencilMode = !root.pencilMode }
    Dialog {
        id: agentDialog
        objectName: "agentInstructionDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(root.width-48,720)
        height: Math.min(root.height-48,620)
        padding: 16
        modal: true
        popupType: Popup.Item
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { radius: 8; color: "#202938"; border.color: "#50627e" }
        header: Label { text: "Instruction de montage · passerelle texte"; color: "#e5eaf2"; font.pixelSize: 18; font.bold: true; padding: 16 }
        contentItem: ColumnLayout {
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: editor && editor.transportConnected ? "MODE CONNECTÉ · Exécution avec confirmation financière" : "MODE MANUEL · Aucun appel IA depuis le Studio"
                color: "#f8c46b"; font.bold: true; wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: "Prépare une demande pour une tâche texte bornée. En mode connecté, enregistre-la puis autorise explicitement le coût. La réponse JSON doit toujours être vérifiée avant application."
                color: "#a9b9cf"; wrapMode: Text.Wrap
            }
            RowLayout {
                Layout.fillWidth: true
                Tool {
                    objectName: "agentTransportButton"
                    text: "Connexion serveur"
                    onClicked: agentTransportDialog.open()
                }
                Label {
                    Layout.fillWidth: true; elide: Text.ElideRight
                    text: editor ? editor.transportMessage : ""
                    color: editor && editor.transportConnected ? "#9de2b3" : "#a9b9cf"
                }
            }
            Label { text: "Instruction"; color: "#e5eaf2"; font.bold: true }
            ScrollView {
                Layout.fillWidth: true; Layout.preferredHeight: 96
                TextArea {
                    id: agentInstruction
                    objectName: "agentInstruction"
                    placeholderText: "Ex. : fais un zoom progressif de 35 % à 60 % sur le clip sélectionné."
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: "#e5eaf2"
                    background: Rectangle { color: "#182230"; border.color: "#50627e"; radius: 4 }
                    onTextChanged: {
                        if (length>1000) text=text.slice(0,1000)
                        if (editor && editor.handoffReady) editor.clearAgentRequest()
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Tool {
                    objectName: "prepareAgentRequestButton"
                    text: "Préparer la demande"
                    enabled: agentInstruction.text.trim().length>0
                    onClicked: {
                        agentReply.text=""
                        editor.prepareAgentRequest(agentInstruction.text)
                    }
                }
                Tool { text: "Copier la demande"; enabled: !!editor && editor.handoffReady; onClicked: editor.copyAgentRequest() }
                Item { Layout.fillWidth: true }
                Label { text: agentInstruction.length+" / 1000"; color: "#a9b9cf" }
            }
            Tool {
                objectName: "agentTaskButton"
                Layout.fillWidth: true
                text: "Tâche IA · estimation et autorisation"
                enabled: !!editor && editor.handoffReady && editor.transportConnected && !editor.transportBusy && !editor.taskBusy
                onClicked: agentTaskDialog.open()
            }
            Label { text: "Réponse JSON de la tâche"; color: "#e5eaf2"; font.bold: true }
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true
                TextArea {
                    id: agentReply
                    objectName: "agentReply"
                    placeholderText: "Coller uniquement l’objet JSON retourné par la tâche."
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: "#e5eaf2"
                    background: Rectangle { color: "#182230"; border.color: "#50627e"; radius: 4 }
                }
            }
            Label {
                Layout.fillWidth: true
                text: agentReply.length>48000 ? "Réponse trop volumineuse (48 000 caractères maximum)" :
                      editor ? editor.handoffMessage : ""
                wrapMode: Text.Wrap; color: "#a9b9cf"
            }
        }
        footer: RowLayout {
            spacing: 8
            Item { Layout.fillWidth: true }
            Tool { text: "Fermer"; onClicked: agentDialog.close() }
            Tool {
                objectName: "verifyAgentReply"
                text: "Vérifier la réponse"
                enabled: !!editor && editor.handoffReady && agentReply.length>0 && agentReply.length<=48000
                onClicked: {
                    if(editor.receiveAgentReply(agentReply.text)){
                        agentDialog.close()
                        proposalDialog.open()
                    }
                }
            }
        }
        onOpened: { agentInstruction.text=""; agentReply.text=""; agentInstruction.forceActiveFocus() }
        onClosed: if(editor) editor.clearAgentRequest()
    }
    Dialog {
        id: agentTransportDialog
        objectName: "agentTransportDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(root.width-48,640)
        height: Math.min(root.height-48,430)
        padding: 16
        modal: true
        popupType: Popup.Item
        closePolicy: Popup.NoAutoClose
        background: Rectangle { radius: 8; color: "#202938"; border.color: "#50627e" }
        header: Label { text: "Connexion locale à Command HQ"; color: "#e5eaf2"; font.pixelSize: 18; font.bold: true; padding: 16 }
        contentItem: ColumnLayout {
            spacing: 10
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: "Démarre le serveur en mode individuel. Dans un autre terminal du projet, exécute python -m ai_studio lien. Colle uniquement le lien local à usage unique."
                color: "#e5eaf2"
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: "La connexion ouvre une session propriétaire et révoque la session navigateur précédente. Aucun envoi de consigne, aucune tâche ni dépense."
                color: "#f8c46b"
            }
            TextField {
                id: agentLoginLink
                objectName: "agentLoginLink"
                Layout.fillWidth: true
                enabled: !!editor && !editor.transportBusy && !editor.transportConnected
                echoMode: TextInput.Password
                maximumLength: 256
                placeholderText: "Lien http://127.0.0.1:…/?cle=…"
                color: "#e5eaf2"
                background: Rectangle { color: "#182230"; border.color: "#50627e"; radius: 4 }
            }
            RowLayout {
                Layout.fillWidth: true
                Tool {
                    objectName: "connectAgentTransport"
                    text: "Connecter"
                    enabled: !!editor && !editor.transportBusy && !editor.transportConnected && agentLoginLink.length>0
                    onClicked: { editor.connectAgentTransport(agentLoginLink.text); agentLoginLink.clear() }
                }
                Tool {
                    text: "Vérifier la session"
                    enabled: !!editor && editor.transportConnected && !editor.transportBusy
                    onClicked: editor.checkAgentTransport()
                }
                Tool {
                    text: "Oublier la session"
                    enabled: !!editor && editor.transportConnected && !editor.transportBusy
                    onClicked: editor.forgetAgentTransport()
                }
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: editor ? editor.transportMessage : ""
                color: editor && editor.transportConnected ? "#9de2b3" : "#a9b9cf"
                font.bold: true
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: editor && editor.transportConnected ? "Agents disponibles : "+editor.transportAgents.map(function(a){return a.id}).join(" · ") : ""
                color: "#a9b9cf"
            }
            Item { Layout.fillHeight: true }
        }
        footer: RowLayout {
            Item { Layout.fillWidth: true }
            Tool { text: "Fermer"; enabled: !!editor && !editor.transportBusy; onClicked: agentTransportDialog.close() }
        }
        onClosed: agentLoginLink.clear()
    }
    Dialog {
        id: agentTaskDialog
        objectName: "agentTaskDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(root.width-48,760)
        height: Math.min(root.height-48,690)
        padding: 16
        modal: true
        popupType: Popup.Item
        closePolicy: Popup.NoAutoClose
        background: Rectangle { radius: 8; color: "#202938"; border.color: "#50627e" }
        header: Label { text: "Tâche IA · autorisation financière"; color: "#e5eaf2"; font.pixelSize: 18; font.bold: true; padding: 16 }
        readonly property var task: editor ? editor.taskView : ({})
        contentItem: ColumnLayout {
            spacing: 8
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: "Seul le serveur appelle le fournisseur. Enregistrer la tâche ne coûte rien. Vérifie la demande exacte avant tout envoi."
                color: "#a9b9cf"
            }
            RowLayout {
                Layout.fillWidth: true
                Label { text: "Agent"; color: "#e5eaf2" }
                ComboBox {
                    id: taskAgent
                    objectName: "agentTaskRole"
                    Layout.fillWidth: true
                    model: editor ? editor.transportAgents : []
                    textRole: "title"
                    valueRole: "id"
                    enabled: !!editor && !editor.taskBusy && !agentTaskDialog.task.created
                }
                Tool {
                    objectName: "createAgentTaskButton"
                    text: "Enregistrer la tâche"
                    enabled: !!editor && editor.transportConnected && !editor.taskBusy && !agentTaskDialog.task.created && taskAgent.currentIndex>=0
                    onClicked: editor.createAgentTask(String(taskAgent.currentValue))
                }
            }
            Label {
                Layout.fillWidth: true; elide: Text.ElideRight
                text: agentTaskDialog.task.title || ""
                color: "#e5eaf2"
            }
            ScrollView {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 75
                TextArea {
                    text: {
                        // Présentation uniquement : le texte transmis et son empreinte restent exacts.
                        const raw = agentTaskDialog.task.prompt || ""
                        const split = raw.lastIndexOf("\n\n")
                        if (split < 0) return raw
                        try {
                            return raw.slice(0,split)+"\n\n"+JSON.stringify(JSON.parse(raw.slice(split+2)),null,2)
                        } catch(e) { return raw }
                    }
                    readOnly: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: "#e5eaf2"
                    background: Rectangle { color: "#182230"; border.color: "#50627e"; radius: 4 }
                }
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: agentTaskDialog.task.id ? "Tâche #"+agentTaskDialog.task.id+" · "+agentTaskDialog.task.status+
                      (agentTaskDialog.task.outcome ? " / "+agentTaskDialog.task.outcome : "")+
                      " · Coût enregistré : "+agentTaskDialog.task.cost+" USD" : "Aucune tâche confirmée."
                color: "#e5eaf2"
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: agentTaskDialog.task.id ? "Fournisseur : "+(agentTaskDialog.task.provider || "—")+
                      " · Modèle : "+(agentTaskDialog.task.model || "—")+
                      " · Estimation : "+agentTaskDialog.task.estimate+" USD · Plafond de tâche : "+
                      agentTaskDialog.task.cap+" USD · Clé : "+(agentTaskDialog.task.credential ? "présente, non validée" : "non confirmée") : ""
                color: "#a9b9cf"
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: "Les tarifs et l'estimation sont déclarés localement. La facture réelle peut différer. Le plafond de réservation ne garantit pas la facture."
                color: "#f8c46b"
            }
            RowLayout {
                Layout.fillWidth: true
                Label { text: "Plafond USD"; color: "#e5eaf2" }
                TextField {
                    id: taskBudget
                    objectName: "agentTaskBudget"
                    Layout.fillWidth: true
                    maximumLength: 24
                    placeholderText: "ex. 0.05"
                    enabled: !!editor && !editor.taskBusy && !!agentTaskDialog.task.canExecute
                    onTextChanged: taskConsent.checked=false
                }
            }
            CheckBox {
                id: taskConsent
                objectName: "agentTaskConsent"
                Layout.fillWidth: true
                enabled: !!editor && !editor.taskBusy && !!agentTaskDialog.task.canExecute
                text: "J’autorise cette requête et la réservation dans la limite saisie."
            }
            Label {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: agentTaskDialog.task.message || ""
                color: "#e5eaf2"
            }
        }
        footer: RowLayout {
            spacing: 8
            Tool {
                text: "Actualiser"
                enabled: !!editor && !editor.taskBusy && editor.transportConnected && !!agentTaskDialog.task.id
                onClicked: { taskConsent.checked=false; taskBudget.clear(); editor.refreshAgentTask() }
            }
            Tool {
                text: "Copier JSON"
                enabled: !!editor && !editor.taskBusy && !!agentTaskDialog.task.canCopy
                onClicked: editor.copyAgentTaskResult()
            }
            Tool {
                objectName: "reviewAgentTaskResultButton"
                text: "Vérifier le résultat"
                enabled: !!editor && !editor.taskBusy && !editor.transportBusy && !!agentTaskDialog.task.canReview
                onClicked: {
                    if (editor.reviewAgentTaskResult()) {
                        agentTaskDialog.close()
                        agentDialog.close()
                        proposalDialog.open()
                    }
                }
            }
            Item { Layout.fillWidth: true }
            Tool { text: "Fermer"; enabled: !!editor && !editor.taskBusy; onClicked: agentTaskDialog.close() }
            Tool {
                objectName: "executeAgentTaskButton"
                text: "Exécuter (payant)"
                enabled: !!editor && editor.transportConnected && !editor.taskBusy && !!agentTaskDialog.task.canExecute &&
                         taskConsent.checked && taskBudget.text.trim().length>0
                onClicked: {
                    editor.executeAgentTask(taskBudget.text,taskConsent.checked)
                    taskConsent.checked=false
                }
            }
        }
        onOpened: {
            taskBudget.clear()
            taskConsent.checked=false
            if (!agentTaskDialog.task.created && editor) {
                for (let i=0;i<editor.transportAgents.length;i++) {
                    if (editor.transportAgents[i].id==="video") { taskAgent.currentIndex=i; break }
                }
            }
        }
    }
    Dialog {
        id: proposalDialog
        objectName: "automationProposalDialog"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(root.width-48,680)
        height: Math.min(root.height-48,560)
        padding: 16
        modal: true
        popupType: Popup.Item
        closePolicy: Popup.CloseOnEscape
        readonly property var review: editor ? editor.proposalReview : ({state:"idle",rows:[]})
        background: Rectangle { radius: 8; color: "#202938"; border.color: "#50627e" }
        header: Label {
            text: "Proposition d'automations"
            color: "#e5eaf2"; font.pixelSize: 18; font.bold: true; padding: 16
        }
        contentItem: ColumnLayout {
            spacing: 10
            Label {
                Layout.fillWidth: true
                text: proposalDialog.review.source==="server" ?
                      "RÉPONSE DU SERVEUR LOCAL · Contenu IA à vérifier" :
                      proposalDialog.review.source==="imported" ?
                      "RÉPONSE IMPORTÉE · Origine non authentifiée · Aucun appel depuis le Studio" :
                      "SIMULATION LOCALE · Aucun agent IA connecté"
                color: "#f8c46b"; font.bold: true; wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                text: proposalDialog.review.message || ""
                color: proposalDialog.review.state === "error" || proposalDialog.review.state === "stale" ? "#ff808e" : "#e5eaf2"
                wrapMode: Text.Wrap
            }
            Label {
                Layout.fillWidth: true
                visible: proposalDialog.review.state === "ready"
                text: "Révision "+proposalDialog.review.revision+" · "+proposalDialog.review.rows.length+
                      " courbe(s) proposée(s)"+
                      (proposalDialog.review.replaced ? " · "+proposalDialog.review.replaced+" remplacement(s)" : "")+
                      (proposalDialog.review.skipped ? " · "+proposalDialog.review.skipped+" clip(s) inchangé(s)" : "")
                color: "#a9b9cf"; wrapMode: Text.Wrap
            }
            RowLayout {
                visible: proposalDialog.review.state === "ready"
                Rectangle { width: 18; height: 2; color: "#a9b9cf" }
                Label { text: "Avant"; color: "#a9b9cf" }
                Rectangle { width: 18; height: 2; color: "#ffb05e" }
                Label { text: "Après"; color: "#ffb05e" }
                Item { Layout.fillWidth: true }
                Label { text: "Temps relatif au clip"; color: "#a9b9cf" }
            }
            ListView {
                id: proposalList
                objectName: "automationProposalList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 8
                model: proposalDialog.review.rows || []
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: reviewCard
                    required property var modelData
                    width: Math.max(0,proposalList.width-12)
                    height: 138
                    radius: 5
                    color: "#182230"
                    border.color: "#394a61"
                    readonly property var dataRow: modelData
                    readonly property string unit: dataRow.parameter === "gain_db" ? " dB" : " %"
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4
                        Label {
                            Layout.fillWidth: true
                            color: "#e5eaf2"; font.bold: true; elide: Text.ElideRight
                            text: reviewCard.dataRow.track_name+" · "+reviewCard.dataRow.clip_name+
                                  " · "+root.parameterNames[reviewCard.dataRow.parameter]
                        }
                        Label {
                            Layout.fillWidth: true
                            color: "#a9b9cf"; elide: Text.ElideRight
                            text: (reviewCard.dataRow.operation==="replace_envelope" ? "Remplacement · " : "Nouvelle courbe · ")+
                                  "Avant : "+(reviewCard.dataRow.before_curve ? reviewCard.dataRow.before_curve.points.length+" points" :
                                     reviewCard.dataRow.before.toFixed(1)+reviewCard.unit)+
                                  "  |  Après : "+reviewCard.dataRow.points.length+" points · "+
                                  ({linear:"Linéaire",hold:"Paliers",bezier:"Bézier",mixed:"Mixte"})[reviewCard.dataRow.curve.interpolation]
                        }
                        Canvas {
                            id: reviewPlot
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            property var rowData: reviewCard.dataRow
                            onRowDataChanged: requestPaint()
                            onWidthChanged: requestPaint()
                            onHeightChanged: requestPaint()
                            onPaint: {
                                let ctx=getContext("2d")
                                ctx.clearRect(0,0,width,height)
                                if (!rowData || width<20 || height<12) return
                                let y=v=>4+(height-8)*(1-(v-rowData.min)/(rowData.max-rowData.min))
                                let x=t=>6+(width-12)*t/rowData.duration
                                ctx.strokeStyle="#394a61"; ctx.lineWidth=1
                                for(let i=0;i<5;i++){
                                    let yy=4+(height-8)*i/4
                                    ctx.beginPath();ctx.moveTo(6,yy);ctx.lineTo(width-6,yy);ctx.stroke()
                                }
                                function drawCurve(curve,color,lineWidth,marks) {
                                    ctx.strokeStyle=color;ctx.lineWidth=lineWidth
                                    ctx.beginPath()
                                    if(!curve){
                                        ctx.moveTo(6,y(rowData.before));ctx.lineTo(width-6,y(rowData.before))
                                    } else {
                                        let pts=curve.points
                                        ctx.moveTo(6,y(pts[0].value/1000))
                                        ctx.lineTo(x(pts[0].offset),y(pts[0].value/1000))
                                        for(let i=1;i<pts.length;i++){
                                            let a=pts[i-1],b=pts[i],span=b.offset-a.offset
                                            let mode=Stroke.segmentMode(pts,curve.interpolation,i-1)
                                            if(mode==="hold"){
                                                ctx.lineTo(x(b.offset),y(a.value/1000))
                                                ctx.lineTo(x(b.offset),y(b.value/1000))
                                            }else if(mode==="bezier"){
                                                ctx.bezierCurveTo(x(a.offset+span*Stroke.handleTime(a,"out_time")/Stroke.HANDLE_UNIT),
                                                    y(a.out_value/1000),
                                                    x(b.offset-span*Stroke.handleTime(b,"in_time")/Stroke.HANDLE_UNIT),
                                                    y(b.in_value/1000),x(b.offset),y(b.value/1000))
                                            }else ctx.lineTo(x(b.offset),y(b.value/1000))
                                        }
                                        ctx.lineTo(width-6,y(pts[pts.length-1].value/1000))
                                    }
                                    ctx.stroke()
                                    if(marks && curve){
                                        ctx.fillStyle=color
                                        for(let point of curve.points){
                                            ctx.beginPath();ctx.arc(x(point.offset),y(point.value/1000),3,0,Math.PI*2);ctx.fill()
                                        }
                                    }
                                }
                                drawCurve(rowData.before_curve,"#a9b9cf",1.5,false)
                                drawCurve(rowData.curve,"#ffb05e",2,true)
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Label { text: "0 s"; color: "#a9b9cf"; font.pixelSize: 10 }
                            Item { Layout.fillWidth: true }
                            Label { text: (reviewCard.dataRow.duration/root.ticks).toFixed(2)+" s"; color: "#a9b9cf"; font.pixelSize: 10 }
                        }
                    }
                }
            }
            Label {
                Layout.fillWidth: true
                text: proposalDialog.review.replaced ?
                      "Attention : les courbes signalées comme remplacées seront écrasées. Ctrl+Z permet d’annuler l’ensemble." :
                      "Aucune modification avant acceptation. Les courbes existantes sont conservées."
                color: "#a9b9cf"; wrapMode: Text.Wrap
            }
        }
        footer: RowLayout {
            spacing: 8
            Item { Layout.fillWidth: true }
            Tool {
                objectName: "rejectAutomationProposal"
                text: proposalDialog.review.state === "ready" ? "Refuser" : "Fermer"
                onClicked: proposalDialog.close()
            }
            Tool {
                objectName: "acceptAutomationProposal"
                text: "Appliquer les courbes"
                enabled: proposalDialog.review.state === "ready"
                onClicked: {
                    let rows=proposalDialog.review.rows
                    let visual=rows.find(r=>root.videoParameters.indexOf(r.parameter)>=0)
                    let audio=rows.find(r=>root.audioParameters.indexOf(r.parameter)>=0)
                    if(editor.acceptAutomationProposal()){
                        proposalDialog.close()
                        root.automationMode=true
                        if(visual) videoParam.currentIndex=root.videoParameters.indexOf(visual.parameter)
                        if(audio) audioParam.currentIndex=root.audioParameters.indexOf(audio.parameter)
                    }
                }
            }
        }
        onClosed: if (editor) editor.rejectAutomationProposal()
    }
    FileDialog {
        id: exportDialog
        title: "Exporter le montage de démonstration (MP4 960×540, 30 i/s)"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Vidéo MP4 (*.mp4)"]
        defaultSuffix: "mp4"
        onAccepted: if (exporter) exporter.start(selectedFile)
    }
    Dialog {
        id: renameDialog
        property string trackId: ""
        title: "Renommer la piste"
        popupType: Popup.Item
        background: Rectangle { radius: 7; color: "#202938"; border.color: "#50627e" }
        header: Label { text: renameDialog.title; color: "#e5eaf2"; padding: 12; font.bold: true }
        modal: true
        standardButtons: Dialog.Ok | Dialog.Cancel
        anchors.centerIn: parent
        TextField {
            id: trackName
            width: 280
            maximumLength: 120
            selectByMouse: true
            onAccepted: renameDialog.accept()
        }
        onOpened: { trackName.forceActiveFocus(); trackName.selectAll() }
        onAccepted: if (editor) editor.renameTrack(trackId, trackName.text)
    }
    ColumnLayout {
        id: mainLayout
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        RowLayout {
            id: studioTitle
            Layout.fillWidth: true
            Label { text: "Studio natif · Timeline interactive"; font.pixelSize: 24; color: "#e5eaf2"
                    Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight }
            Tool {
                objectName: "agentInstructionButton"
                visible: !!editor && editor.automationAvailable
                enabled: root.idleGesture && !!editor && editor.selectionCount>0
                text: "Instruction IA"
                onClicked: { editor.pausePreview(); agentDialog.open() }
                ToolTip.visible: hovered
                ToolTip.text: "Tâche texte bornée · autorisation financière explicite"
            }
            Tool {
                objectName: "automationProposalButton"
                visible: !!editor && editor.automationAvailable
                enabled: root.idleGesture && !!editor && editor.selectionCount>0
                text: "Proposer IA (démo)"
                onClicked: {
                    editor.prepareAutomationProposal()
                    proposalDialog.open()
                }
                ToolTip.visible: hovered
                ToolTip.text: "Sélectionne les clips concernés · générateur simulé, sans appel réseau"
            }
            Label {
                visible: !!exporter && exporter.busy
                text: exporter ? exporter.phase+" · r"+exporter.revision : ""
                color: "#a9b9cf"; elide: Text.ElideRight; Layout.maximumWidth: 200
            }
            ProgressBar {
                visible: !!exporter && exporter.busy
                from: 0; to: 100; value: exporter ? exporter.progress : 0
                Layout.preferredWidth: 110
            }
            Tool {
                visible: !!exporter && exporter.busy
                text: "Annuler l'export"
                onClicked: exporter.cancel()
            }
            Tool {
                objectName: "exportButton"
                visible: !!exporter
                enabled: !!exporter && !exporter.busy && root.idleGesture && !!av && av.validImage
                text: "Exporter MP4"
                onClicked: exportDialog.open()
            }
        }
        Label {
            id: studioSubtitle
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: exporter && exporter.error ? exporter.error :
                  exporter && exporter.resultPath ? "MP4 vérifié · révision "+exporter.revision+" · "+exporter.resultPath :
                  exporter && exporter.phase==="Export annulé" ? "Export annulé · aucun fichier remis" :
                  av ? "Fixtures locales · aperçu MLT · MP4 local 960×540 / 30 i/s · publication v3 désactivée" :
                  editor && editor.automationAvailable ? "Lot 07C · édition des enveloppes v3 · sans rendu audiovisuel" :
                  "Fixtures locales · modèle Command HQ v2 · montage sans moniteur vidéo (04A)"
            color: exporter && exporter.error ? "#ff808e" : exporter && exporter.resultPath ? "#59e5ca" : "#a9b9cf"
            ToolTip.visible: subtitleHover.hovered
            ToolTip.text: text
            HoverHandler { id: subtitleHover }
        }
        RowLayout {
            id: upperWorkspace
            objectName: "upperWorkspace"
            visible: root.upperVisible
            Layout.fillWidth: true
            Layout.fillHeight: false
            Layout.minimumHeight: root.monitorHeight
            Layout.preferredHeight: root.monitorHeight
            Layout.maximumHeight: root.monitorHeight
            spacing: 8
        Rectangle {
            visible: !!av
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: "#1a2230"
            radius: 8
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                RowLayout {
                    Label { text: "MONITEUR PROGRAMME"; color: "#a9b9cf"; font.bold: true }
                    Item { Layout.fillWidth: true }
                    Label { text: av ? av.status : ""; color: "#e5eaf2"; elide: Text.ElideRight; Layout.fillWidth: true; Layout.maximumWidth: 650 }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: "#070a10"
                    Image {
                        id: programImage
                        anchors.fill: parent
                        fillMode: Image.PreserveAspectFit
                        source: av && av.imageSerial > 0 && av.visibleImage ? "image://editpreview/" + av.imageSerial : ""
                        cache: false
                        asynchronous: false
                    }
                    Item {
                        id: monitorCanvas
                        objectName: "monitorCanvas"
                        anchors.centerIn: parent
                        width: programImage.paintedWidth
                        height: programImage.paintedHeight
                        clip: true
                        property var selected: editor ? editor.monitorState : ({})
                        property bool dragging: false
                        property bool resizing: false
                        property bool moved: false
                        property bool snapEnabled: true
                        // -1 : aucun repère ; 0 : bord gauche/haut ; 1 : centre ; 2 : bord droit/bas.
                        property int guideX: -1
                        property int guideY: -1
                        property string activeId: ""
                        property real draftScale: 100
                        property real draftX: 0
                        property real draftY: 0
                        property real draftOpacity: 100
                        property real startMouseX: 0
                        property real startMouseY: 0
                        property real startScale: 100
                        property real startX: 0
                        property real startY: 0
                        property real vectorX: 0
                        property real vectorY: 0
                        readonly property bool eligible: !!av && !!selected.id && selected.kind === "video" && !selected.locked &&
                            !selected.hidden && root.displayedHead >= selected.start &&
                            root.displayedHead < selected.start+selected.duration &&
                            root.rulerPreview < 0 && !root.gestureKind &&
                            !av.playingOrPreparing && av.validImage
                        visible: dragging || eligible
                        function clamp(n, low, high) {
                            return Math.max(low, Math.min(high, Math.round(n)))
                        }
                        function snapAxis(raw, extent, box, imageSize, viewportSize, bypass) {
                            // Le modèle stocke les positions en pourcentage entier.
                            // Aligner le rectangle visible (portrait compris), non le cadre source.
                            let free = clamp(raw,-100,100)
                            if (!snapEnabled || bypass || viewportSize <= 0)
                                return {value:free, guide:-1}
                            let origin = Math.floor((imageSize-box)/2)+Math.floor((box-extent)/2)
                            let targets = [-origin, imageSize/2-origin-extent/2, imageSize-origin-extent]
                            let best = -1
                            let distance = 9
                            let value = free
                            for (let i=0; i<targets.length; ++i) {
                                let target = targets[i]*100/imageSize
                                if (target < -100 || target > 100) continue
                                let gap = Math.abs(raw-target)*viewportSize/100
                                if (gap < distance) {
                                    distance = gap
                                    value = clamp(target,-100,100)
                                    best = i
                                }
                            }
                            return {value:value, guide:best}
                        }
                        function begin(point, resize) {
                            if (!eligible || !root.idleGesture || !width || !height) return
                            if (!editor.beginMonitorTransform(selected.id)) return
                            root.contentItem.forceActiveFocus()
                            activeId = selected.id
                            startScale = draftScale = selected.scale
                            startX = draftX = selected.x
                            startY = draftY = selected.y
                            draftOpacity = selected.opacity
                            startMouseX = point.x
                            startMouseY = point.y
                            vectorX = point.x-width*(0.5+startX/100)
                            vectorY = point.y-height*(0.5+startY/100)
                            resizing = resize
                            moved = false
                            guideX = guideY = -1
                            dragging = true
                        }
                        function update(point, bypass) {
                            if (!dragging) return
                            let dx = point.x-startMouseX
                            let dy = point.y-startMouseY
                            if (!moved && Math.abs(dx)<3 && Math.abs(dy)<3) return
                            moved = true
                            guideX = guideY = -1
                            if (resizing) {
                                let denom = vectorX*vectorX+vectorY*vectorY
                                let ratio = denom > 0 ? 1+((point.x-startMouseX)*vectorX+
                                             (point.y-startMouseY)*vectorY)/denom : 1
                                draftScale = clamp(startScale*ratio,25,200)
                            } else {
                                let sx = snapAxis(startX+dx*100/width,selectionFrame.pixelW,
                                                  selectionFrame.boxW,960,width,bypass)
                                let sy = snapAxis(startY+dy*100/height,selectionFrame.pixelH,
                                                  selectionFrame.pixelH,540,height,bypass)
                                draftX = Math.abs(dx)<0.001 && sx.guide<0 ? startX : sx.value
                                draftY = Math.abs(dy)<0.001 && sy.guide<0 ? startY : sy.value
                                guideX = sx.guide
                                guideY = sy.guide
                            }
                            editor.previewMonitorTransform(draftScale,draftX,draftY,draftOpacity)
                        }
                        function finish(point, bypass) {
                            if (!dragging) return
                            update(point,bypass)
                            let cid = activeId
                            let commit = moved
                            dragging = false
                            guideX = guideY = -1
                            if (commit) editor.finishMonitorTransform(cid,resizing,draftScale,draftX,draftY)
                            else editor.cancelMonitorTransform()
                        }
                        function cancel() {
                            if (!dragging) return
                            dragging = false
                            guideX = guideY = -1
                            editor.cancelMonitorTransform()
                        }
                        Rectangle {
                            objectName: "monitorGuideX"
                            visible: monitorCanvas.dragging && monitorCanvas.guideX >= 0
                            z: 2
                            width: 1
                            height: parent.height
                            x: Math.max(0,Math.min(parent.width-1,monitorCanvas.guideX*parent.width/2))
                            color: "#59e5ca"
                        }
                        Rectangle {
                            objectName: "monitorGuideY"
                            visible: monitorCanvas.dragging && monitorCanvas.guideY >= 0
                            z: 2
                            height: 1
                            width: parent.width
                            y: Math.max(0,Math.min(parent.height-1,monitorCanvas.guideY*parent.height/2))
                            color: "#59e5ca"
                        }
                        // Frame geometry follows the actual letterboxed image,
                        // including the canonical proxy's even-pixel rounding.
                        Rectangle {
                            id: selectionFrame
                            property real s: monitorCanvas.dragging ? monitorCanvas.draftScale : (monitorCanvas.selected.scale || 100)
                            property real tx: monitorCanvas.dragging ? monitorCanvas.draftX : (monitorCanvas.selected.x || 0)
                            property real ty: monitorCanvas.dragging ? monitorCanvas.draftY : (monitorCanvas.selected.y || 0)
                            property int rotationValue: monitorCanvas.selected.rotation || 0
                            property int boxW: Math.max(2, Math.floor(960*s/200)*2)
                            property int pixelH: Math.max(2, Math.floor(540*s/200)*2)
                            property int pixelW: rotationValue === 90 || rotationValue === 270 ?
                                                Math.max(2, Math.min(boxW,Math.floor(pixelH*540/(2*960))*2)) : boxW
                            width: pixelW/960*monitorCanvas.width
                            height: pixelH/540*monitorCanvas.height
                            x: (Math.floor((960-boxW)/2)+Math.round(960*tx/100)+Math.floor((boxW-pixelW)/2))/960*monitorCanvas.width
                            y: (Math.floor((540-pixelH)/2)+Math.round(540*ty/100))/540*monitorCanvas.height
                            color: "transparent"
                            border.color: "#f8c46b"
                            border.width: 1
                            MouseArea {
                                objectName: "monitorMove"
                                anchors.fill: parent
                                cursorShape: Qt.SizeAllCursor
                                onPressed: function(mouse) { monitorCanvas.begin(mapToItem(monitorCanvas,mouse.x,mouse.y),false) }
                                onPositionChanged: function(mouse) { if (pressed) monitorCanvas.update(mapToItem(monitorCanvas,mouse.x,mouse.y), (mouse.modifiers & Qt.ShiftModifier) !== 0) }
                                onReleased: function(mouse) { monitorCanvas.finish(mapToItem(monitorCanvas,mouse.x,mouse.y), (mouse.modifiers & Qt.ShiftModifier) !== 0) }
                                onCanceled: monitorCanvas.cancel()
                            }
                            Repeater {
                                model: 4
                                delegate: Rectangle {
                                    required property int index
                                    width: 10; height: 10
                                    x: (index%2 ? selectionFrame.width : 0)-width/2
                                    y: (index>=2 ? selectionFrame.height : 0)-height/2
                                    color: "#f8c46b"
                                    border.color: "#10141c"
                                    MouseArea {
                                        anchors.fill: parent
                                        anchors.margins: -4
                                        cursorShape: index===0 || index===3 ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor
                                        onPressed: function(mouse) { monitorCanvas.begin(mapToItem(monitorCanvas,mouse.x,mouse.y),true) }
                                        onPositionChanged: function(mouse) { if (pressed) monitorCanvas.update(mapToItem(monitorCanvas,mouse.x,mouse.y), (mouse.modifiers & Qt.ShiftModifier) !== 0) }
                                        onReleased: function(mouse) { monitorCanvas.finish(mapToItem(monitorCanvas,mouse.x,mouse.y), (mouse.modifiers & Qt.ShiftModifier) !== 0) }
                                        onCanceled: monitorCanvas.cancel()
                                    }
                                }
                            }
                        }
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: !!av && !av.visibleImage
                        text: "Préparation de l’aperçu…"
                        color: "#a9b9cf"
                    }
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    Tool { text: av && av.playingOrPreparing ? "Pause" : "Lecture"; enabled: root.idleGesture && !!av && (av.ready || av.playingOrPreparing); onClicked: av.toggle() }
                    Label { text: monitorCanvas.dragging && (monitorCanvas.guideX>=0 || monitorCanvas.guideY>=0) ?
                                  "Alignement" : monitorCanvas.eligible || monitorCanvas.dragging ?
                                  (monitorCanvas.selected.hasAutomation ? "Glisser · Points auto · Coins : échelle" : "Glisser · Coins : échelle · Maj : libre") : "Sélectionner un clip à la tête de lecture";
                            color: monitorCanvas.dragging && (monitorCanvas.guideX>=0 || monitorCanvas.guideY>=0) ? "#59e5ca" : "#a9b9cf";
                            elide: Text.ElideRight; Layout.fillWidth: true }
                    Tool {
                        objectName: "monitorSnapToggle"
                        text: monitorCanvas.snapEnabled ? "Align. ✓" : "Align. ×"
                        enabled: root.idleGesture
                        onClicked: monitorCanvas.snapEnabled = !monitorCanvas.snapEnabled
                        ToolTip.visible: hovered
                        ToolTip.text: "Accrochage aux bords et au centre du moniteur (Maj : désactiver pendant le geste)"
                    }
                    Label { text: "Crête PCM"; color: "#a9b9cf" }
                    Rectangle {
                        width: 140; height: 10; radius: 3; color: "#10141c"
                        Rectangle { width: parent.width*(av ? av.peak : 0); height: parent.height; radius: 3; color: "#48b987" }
                    }
                }
            }
        }
            Rectangle {
                id: inspectorPanel
                objectName: "inspectorPanel"
                visible: root.inspectorOpen
                Layout.preferredWidth: av ? 300 : 360
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                Layout.fillWidth: !av
                radius: 8
                color: "#1a2230"
                border.color: "#303d50"
                property var selected: editor ? editor.inspector : ({})
                property string clipId: ""
                readonly property bool editableClip: !!selected.id && !selected.locked
                property bool fadeTab: false
                readonly property bool showFades: fadeTab || selected.kind === "audio"
                readonly property bool fadeValid: fadeInField.value+fadeOutField.value <= Math.floor((selected.duration || 0)/root.frameTicks)
                readonly property bool fadeDirty: !!clipId && clipId === selected.id &&
                    (fadeInField.value !== selected.fadeInFrames || fadeOutField.value !== selected.fadeOutFrames)
                readonly property bool dirty: showFades ? fadeDirty : (!!clipId && clipId === selected.id &&
                    (scaleField.value !== selected.scale || xField.value !== selected.x ||
                     yField.value !== selected.y || opacityField.value !== selected.opacity ||
                     [0,90,180,270][rotationField.currentIndex] !== selected.rotation))
                readonly property bool editingText: visible && (scaleField.activeFocus || xField.activeFocus ||
                    yField.activeFocus || opacityField.activeFocus || rotationField.activeFocus ||
                    rotationField.popup.visible || fadeInField.activeFocus || fadeOutField.activeFocus)
                function reload() {
                    let item = editor ? editor.inspector : ({})
                    if (clipId !== (item.id || "")) fadeTab = item.kind === "audio"
                    clipId = item.id || ""
                    fadeInField.to = fadeOutField.to = Math.floor((item.duration || 0)/root.frameTicks)
                    fadeInField.value = item.fadeInFrames || 0
                    fadeOutField.value = item.fadeOutFrames || 0
                    scaleField.value = item.id ? item.scale : 100
                    xField.value = item.id ? item.x : 0
                    yField.value = item.id ? item.y : 0
                    opacityField.value = item.id ? item.opacity : 100
                    rotationField.currentIndex = item.id ? [0,90,180,270].indexOf(item.rotation) : 0
                }
                function applyDraft() {
                    if (!editableClip || !dirty || !root.idleGesture || clipId !== selected.id) return
                    if (showFades) {
                        if (fadeValid) editor.setFades(clipId,fadeInField.value,fadeOutField.value)
                    } else editor.setVisualTransform(clipId, scaleField.value, xField.value, yField.value,
                                              opacityField.value, [0,90,180,270][rotationField.currentIndex])
                }
                Component.onCompleted: reload()
                Connections {
                    target: editor
                    function onInspectorChanged() { inspectorPanel.reload() }
                }
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 9
                    spacing: 4
                    RowLayout {
                        Label { text: "INSPECTEUR"; color: "#a9b9cf"; font.bold: true }
                        Item { Layout.fillWidth: true }
                        Tool { text: inspectorPanel.showFades ? "Image" : "Fondus"; objectName: "inspectorFadeTab"
                            visible: inspectorPanel.selected.kind === "video"
                            enabled: root.idleGesture
                            Layout.preferredHeight: 24
                            onClicked: inspectorPanel.fadeTab = !inspectorPanel.fadeTab }

                        Tool { text: "×"; Layout.preferredWidth: 27; Layout.preferredHeight: 24; onClicked: root.inspectorOpen = false }
                    }
                    Label {
                        Layout.fillWidth: true
                        text: inspectorPanel.selected.id ? inspectorPanel.selected.name +
                              (inspectorPanel.selected.locked ? " · Verrouillé" : "") : "Sélectionner un clip"
                        color: "#e5eaf2"
                        font.bold: true
                        elide: Text.ElideRight
                    }
                    GridLayout {
                        visible: !!inspectorPanel.selected.id && !inspectorPanel.showFades
                        enabled: inspectorPanel.editableClip && root.idleGesture
                        columns: 2
                        Layout.fillWidth: true
                        rowSpacing: 4
                        columnSpacing: 8
                        Label { text: "Échelle (%)"; color: "#e5eaf2" }
                        SpinBox { id: scaleField; objectName: "inspectorScale"; from: 25; to: 200; editable: true; Layout.fillWidth: true; Layout.preferredHeight: 28 }
                        Label { text: "Position X (%)"; color: "#e5eaf2" }
                        SpinBox { id: xField; objectName: "inspectorX"; from: -100; to: 100; editable: true; Layout.fillWidth: true; Layout.preferredHeight: 28 }
                        Label { text: "Position Y (%)"; color: "#e5eaf2" }
                        SpinBox { id: yField; from: -100; to: 100; editable: true; Layout.fillWidth: true; Layout.preferredHeight: 28 }
                        Label { text: "Opacité (%)"; color: "#e5eaf2" }
                        SpinBox { id: opacityField; from: 0; to: 100; editable: true; Layout.fillWidth: true; Layout.preferredHeight: 28 }
                        Label { text: "Rotation"; color: "#e5eaf2" }
                ComboBox {
                    id: rotationField
                    objectName: "inspectorRotation"
                    model: ["0°", "90°", "180°", "270°"]
                    Layout.fillWidth: true
                    Layout.preferredHeight: 28
                    popup.popupType: Popup.Item
                    palette.base: "#202938"
                    palette.window: "#202938"
                    palette.button: "#253044"
                    palette.text: "#e5eaf2"
                    palette.buttonText: "#e5eaf2"
                    contentItem: Text {
                        leftPadding: 8
                        rightPadding: (rotationField.indicator ? rotationField.indicator.width : 0)+8
                        text: rotationField.displayText
                        color: "#e5eaf2"
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle { radius: 4; color: "#253044"; border.color: "#50627e" }
                    delegate: ItemDelegate {
                        id: rotationOption
                        required property string modelData
                        required property int index
                        width: rotationField.width
                        highlighted: rotationField.highlightedIndex === index
                        contentItem: Text { text: modelData; color: "#e5eaf2"; verticalAlignment: Text.AlignVCenter }
                        background: Rectangle { color: rotationOption.highlighted ? "#36547a" : "#202938" }
                    }
                    popup.background: Rectangle { color: "#202938"; border.color: "#50627e"; radius: 4 }
                }
                    }
                    GridLayout {
                        visible: !!inspectorPanel.selected.id && inspectorPanel.showFades
                        enabled: inspectorPanel.editableClip && root.idleGesture
                        columns: 2
                        Layout.fillWidth: true
                        Label { text: "Entrée (images)"; color: "#e5eaf2" }
                        SpinBox { id: fadeInField; objectName: "fadeInField"; from: 0
                            to: 0
                            editable: true; Layout.fillWidth: true }
                        Label { text: "Sortie (images)"; color: "#e5eaf2" }
                        SpinBox { id: fadeOutField; objectName: "fadeOutField"; from: 0
                            to: 0
                            editable: true; Layout.fillWidth: true }
                        Label {
                            Layout.columnSpan: 2; Layout.fillWidth: true
                            text: "Entrée : "+(fadeInField.value/30).toFixed(2)+" s · Sortie : "+(fadeOutField.value/30).toFixed(2)+" s"
                            color: "#a9b9cf"; wrapMode: Text.Wrap
                        }
                        Label {
                            Layout.columnSpan: 2; Layout.fillWidth: true
                            text: inspectorPanel.fadeValid ? "30 images = 1 seconde" : "Fondus plus longs que le clip"
                            color: inspectorPanel.fadeValid ? "#a9b9cf" : "#ff808e"
                            wrapMode: Text.Wrap
                        }
                    }
                    Item { Layout.fillHeight: true }
                    Label {
                        Layout.fillWidth: true
                        text: !inspectorPanel.selected.id ? "Les propriétés apparaissent ici." :
                              inspectorPanel.dirty ? "Modifications à appliquer" : inspectorPanel.showFades ? "Fondus linéaires" :
                              inspectorPanel.selected.hasAutomation ? "Valeurs statiques · courbes prioritaires" : "Position en % du cadre · centre = 0"
                        color: inspectorPanel.dirty ? "#f8c46b" : "#a9b9cf"
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        visible: !!inspectorPanel.selected.id
                        Tool {
                            text: "Réinitialiser"
                            enabled: inspectorPanel.editableClip && root.idleGesture
                            Layout.fillWidth: true
                            Layout.preferredHeight: 28
                            onClicked: {
                                if (inspectorPanel.showFades) {
                                    fadeInField.value = 0
                                    fadeOutField.value = 0
                                    return
                                }
                                scaleField.value = 100
                                xField.value = 0
                                yField.value = 0
                                opacityField.value = 100
                                rotationField.currentIndex = 0
                            }
                        }
                        Tool {
                            text: "Appliquer"
                            objectName: "inspectorApply"
                            enabled: inspectorPanel.editableClip && inspectorPanel.dirty && root.idleGesture &&
                                     (!inspectorPanel.showFades || inspectorPanel.fadeValid)
                            Layout.fillWidth: true
                            Layout.preferredHeight: 28
                            onClicked: inspectorPanel.applyDraft()
                        }
                    }
                }
            }
        }
        Rectangle {
            id: workspaceDivider
            objectName: "workspaceDivider"
            visible: root.upperVisible
            Layout.fillWidth: true
            Layout.minimumHeight: 10
            Layout.preferredHeight: 10
            Layout.maximumHeight: 10
            radius: 4
            color: dividerDrag.containsMouse || dividerDrag.pressed ? "#36547a" : "#253044"
            Rectangle {
                anchors.centerIn: parent
                width: 44; height: 3; radius: 1.5
                color: "#a9b9cf"
            }
            MouseArea {
                id: dividerDrag
                objectName: "workspaceDividerDrag"
                anchors.fill: parent
                hoverEnabled: true
                enabled: root.idleGesture
                cursorShape: Qt.SizeVerCursor
                property real pressY: 0
                property real pressHeight: 0
                onPressed: function(mouse) {
                    pressY = mapToItem(root.contentItem, mouse.x, mouse.y).y
                    pressHeight = root.monitorHeight
                }
                onPositionChanged: function(mouse) {
                    if (!pressed) return
                    let dy = mapToItem(root.contentItem, mouse.x, mouse.y).y-pressY
                    root.preferredMonitorHeight = Math.max(root.minimumMonitorHeight,
                        Math.min(root.maximumMonitorHeight, pressHeight+dy))
                }
                onDoubleClicked: root.preferredMonitorHeight = root.minimumMonitorHeight
            }
        }
        RowLayout {
            id: transportBar
            Tool { text: "Annuler"; enabled: root.idleGesture && !!editor && editor.canUndo; onClicked: editor.undo() }
            Tool { text: "Rétablir"; enabled: root.idleGesture && !!editor && editor.canRedo; onClicked: editor.redo() }
            Tool { text: "Scinder"; enabled: root.idleGesture && !!editor && editor.selectionCount === 1; onClicked: editor.split() }
            Tool { text: "Supprimer"; enabled: root.idleGesture && !!editor && editor.selectionCount > 0; onClicked: editor.remove() }
            CheckBox { id: magnetBox; text: "Magnétisme"; checked: true; enabled: root.idleGesture; onToggled: if (editor) editor.snapping(checked) }
            Label { text: "Zoom"; color: "#a9b9cf" }
            Tool {
                text: "−"; objectName: "timelineZoomOut"
                enabled: root.idleGesture && root.scalePx > root.fitScale+0.001
                onClicked: root.setZoom(root.scalePx/1.5)
            }
            Slider {
                id: zoomSlider
                from: root.fitScale; to: root.maximumScale; value: root.scalePx
                Layout.preferredWidth: 110; Layout.minimumWidth: 60
                enabled: root.idleGesture && to > from
                onMoved: root.setZoom(value)
            }
            Tool {
                text: "+"; objectName: "timelineZoomIn"
                enabled: root.idleGesture && root.scalePx < root.maximumScale-0.001
                onClicked: root.setZoom(root.scalePx*1.5)
            }
            Tool {
                text: "Ajuster"; objectName: "timelineFit"
                enabled: root.idleGesture
                onClicked: root.setZoom(root.fitScale)
            }
            Item { Layout.fillWidth: true }
            Tool { text: "|◀"; enabled: root.idleGesture; onClicked: root.stepHead(-root.horizonTicks) }
            Tool { text: "−1i"; enabled: root.idleGesture; onClicked: root.stepHead(-root.frameTicks) }
            Label { text: (root.displayedHead/root.ticks).toFixed(3) + " s · #" + Math.round(root.displayedHead/root.frameTicks); color: "#e5eaf2" }
            Tool { text: "+1i"; enabled: root.idleGesture; onClicked: root.stepHead(root.frameTicks) }
        }
        Label { id: headHelp; text: "Tête rouge : saisir la poignée ou la ligne · ←/→ : une image · Alt : saisir le clip sous la ligne · Projet test : "+root.horizonSeconds+" s"; color: "#a9b9cf"; wrapMode: Text.Wrap; Layout.fillWidth: true }
        RowLayout {
            id: trackBar
            Tool { text: "+ Vidéo"; enabled: root.idleGesture && root.trackCount < 8; onClicked: editor.addTrack("video") }
            Tool { text: "+ Audio"; enabled: root.idleGesture && root.trackCount < 8; onClicked: editor.addTrack("audio") }
            CheckBox { id: overwriteBox; text: "Écrasement"; checked: true; enabled: root.idleGesture }
            Tool {
                text: root.inspectorOpen ? "Inspecteur ✓" : "Inspecteur"
                enabled: root.idleGesture
                onClicked: root.inspectorOpen = !root.inspectorOpen
            }
            Label { text: root.trackCount + "/8 pistes · clic sur le nom pour renommer"; color: "#a9b9cf" }
            Item { Layout.fillWidth: true }
            Label { text: "L : verrou · V/M : visibilité / sourdine"; color: "#a9b9cf" }
        }
        RowLayout {
            id: editHelp
            Layout.fillWidth: true
            Tool {
                visible: !!editor && editor.automationAvailable
                text: root.automationMode ? "Automation ✓ (A)" : "Automation (A)"
                enabled: root.idleGesture
                onClicked: root.automationMode = !root.automationMode
            }
            Tool {
                visible: root.automationMode
                objectName: "automationPencil"
                text: root.pencilMode ? "Crayon ✓ (B)" : "Crayon (B)"
                enabled: root.idleGesture
                onClicked: root.pencilMode = !root.pencilMode
            }
            Label { visible: root.automationMode; text: "Vidéo"; color: "#a9b9cf" }
            ComboBox {
                id: videoParam
                visible: root.automationMode
                enabled: root.idleGesture
                model: ["Opacité","Échelle","Position X","Position Y"]
                Layout.preferredWidth: 120
                palette.window: "#202938"; palette.base: "#202938"
                popup.background: Rectangle { color: "#202938"; border.color: "#50627e" }
            }
            Label { visible: root.automationMode; text: "Audio"; color: "#a9b9cf" }
            ComboBox {
                id: audioParam
                visible: root.automationMode
                enabled: root.idleGesture
                model: ["Volume","Gain (dB)"]
                Layout.preferredWidth: 110
                palette.window: "#202938"; palette.base: "#202938"
                popup.background: Rectangle { color: "#202938"; border.color: "#50627e" }
            }
            Label {
                text: root.automationMode ? (root.pencilMode ? "Dessiner · Clic droit : courbe" :
                    "Glisser : point/poignée · Maj : poignée verticale · Double-clic : point") :
                    "Ctrl + clic : sélection multiple · Alt + glisser : copie · Clic droit : édition · Ctrl+C / X / V / D"
                color: "#a9b9cf"; wrapMode: Text.Wrap; Layout.fillWidth: true
            }
        }
        RowLayout {
            id: timelineWorkspace
            objectName: "timelineWorkspace"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: root.minimumTimelineHeight
            Layout.preferredHeight: root.timelineHeight
            spacing: 0
            Flickable {
                Layout.preferredWidth: 204
                Layout.fillHeight: true
                contentWidth: 204
                contentHeight: root.timelineHeight
                contentY: scroll.contentY
                interactive: false
                clip: true
                Column {
                    width: 204
                    Rectangle {
                        width: 204; height: 36; color: "#1a2230"
                        Label { anchors.centerIn: parent; text: "PISTES"; color: "#a9b9cf" }
                    }
                    Repeater {
                        model: editor ? editor.rows : []
                        delegate: Rectangle {
                            id: trackHeader
                            required property var modelData
                            required property int index
                            width: 204; height: root.laneHeight
                            color: modelData.locked ? "#333544" : "#1a2230"
                            border.color: "#303d50"
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 4
                                spacing: 2
                                RowLayout {
                                    Tool {
                                        text: trackHeader.modelData.name
                                        Layout.fillWidth: true
                                        enabled: root.idleGesture && !trackHeader.modelData.locked
                                        onClicked: {
                                            renameDialog.trackId = trackHeader.modelData.id
                                            trackName.text = trackHeader.modelData.name
                                            renameDialog.open()
                                        }
                                    }
                                    Tool {
                                        text: "↑"
                                        Layout.preferredWidth: 29
                                        enabled: root.idleGesture && !trackHeader.modelData.locked && trackHeader.index > 0 &&
                                                 editor.rows[trackHeader.index-1].type === trackHeader.modelData.type &&
                                                 !editor.rows[trackHeader.index-1].locked
                                        onClicked: editor.reorderTrack(trackHeader.modelData.id, -1)
                                    }
                                    Tool {
                                        text: "↓"
                                        Layout.preferredWidth: 29
                                        enabled: root.idleGesture && !trackHeader.modelData.locked && trackHeader.index+1 < root.trackCount &&
                                                 editor.rows[trackHeader.index+1].type === trackHeader.modelData.type &&
                                                 !editor.rows[trackHeader.index+1].locked
                                        onClicked: editor.reorderTrack(trackHeader.modelData.id, 1)
                                    }
                                }
                                RowLayout {
                                    Tool {
                                        text: trackHeader.modelData.locked ? "L ✓" : "L"
                                        Layout.fillWidth: true
                                        enabled: root.idleGesture
                                        onClicked: editor.toggleTrack(trackHeader.modelData.id, "locked")
                                    }
                                    Tool {
                                        text: trackHeader.modelData.type === "video" ?
                                              (trackHeader.modelData.hidden ? "V ×" : "V ✓") :
                                              (trackHeader.modelData.muted ? "M ✓" : "M")
                                        Layout.fillWidth: true
                                        enabled: root.idleGesture
                                        onClicked: editor.toggleTrack(trackHeader.modelData.id,
                                                   trackHeader.modelData.type === "video" ? "hidden" : "muted")
                                    }
                                    Tool {
                                        text: "→"
                                        Layout.fillWidth: true
                                        enabled: root.idleGesture && !!editor && editor.selectionCount === 1 && !trackHeader.modelData.locked
                                        onClicked: editor.moveToTrack(trackHeader.modelData.id)
                                    }
                                    Tool {
                                        text: "×"
                                        Layout.preferredWidth: 29
                                        enabled: root.idleGesture && !trackHeader.modelData.locked && trackHeader.modelData.clips.length === 0
                                        onClicked: editor.removeTrack(trackHeader.modelData.id)
                                    }
                                }
                            }
                        }
                    }
                }
            }
            Flickable {
                id: scroll
                objectName: "timelineViewport"
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: Math.max(width, root.horizonSeconds * root.scalePx)
                contentHeight: root.timelineHeight
                clip: true
                interactive: false
                ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                Rectangle {
                    width: scroll.contentWidth; height: 36
                    color: "#202938"
                    Repeater {
                        model: Math.floor(root.horizonFrames/root.rulerMinorFrames)+1
                        delegate: Item {
                            id: tickMark
                            required property int index
                            readonly property int frame: index*root.rulerMinorFrames
                            readonly property bool major: frame%root.rulerMajorFrames === 0
                            x: Math.min(scroll.contentWidth-1,frame*root.scalePx/30)
                            width: 1
                            height: 36
                            Rectangle {
                                anchors.bottom: parent.bottom
                                width: 1
                                height: tickMark.major ? 11 : 5
                                color: tickMark.major ? "#a9b9cf" : "#52627a"
                            }
                            Label {
                                visible: tickMark.major
                                text: root.rulerLabel(tickMark.frame)
                                x: tickMark.frame === root.horizonFrames ? -implicitWidth-4 : 4
                                y: 4
                                color: "#a9b9cf"
                            }
                        }
                    }
                    MouseArea {
                        anchors.fill: parent
                        objectName: "timelineRuler"
                        cursorShape: Qt.PointingHandCursor
                        onPressed: function(mouse) { root.beginHead(mapToItem(scroll, mouse.x, 0).x, false) }
                        onPositionChanged: function(mouse) { if (pressed) root.updateHead(mapToItem(scroll, mouse.x, 0).x) }
                        onReleased: function(mouse) { root.endHead(mapToItem(scroll, mouse.x, 0).x) }
                        onCanceled: root.cancelHead()
                    }
                }
                Repeater {
                    model: editor ? editor.rows : []
                    delegate: Rectangle {
                        id: lane
                        required property var modelData
                        required property int index
                        y: 36 + index * root.laneHeight
                        width: scroll.contentWidth; height: root.laneHeight
                        property bool dropTarget: root.gestureMoved && root.gestureKind === "move" &&
                                                  root.gestureClips.length === 1 && root.gestureLane === index
                        color: dropTarget ? (root.gestureError ? "#492d38" : root.gestureOverlapCount ? "#4b3b25" : "#283f49") :
                               index % 2 ? "#202938" : "#19212e"
                        border.color: dropTarget ? (root.gestureError ? "#ff808e" : root.gestureOverlapCount ? "#f8c46b" : "#74d5a5") : "#303d50"
                        MouseArea {
                            anchors.fill: parent
                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                            onPressed: function(mouse) {
                                if (mouse.button === Qt.LeftButton)
                                    root.beginHead(mapToItem(scroll, mouse.x, 0).x, false)
                            }
                            onClicked: function(mouse) {
                                if (mouse.button === Qt.RightButton && root.idleGesture)
                                    clipMenu.openOn(lane.modelData.id)
                            }
                            onPositionChanged: function(mouse) { if (pressed) root.updateHead(mapToItem(scroll, mouse.x, 0).x) }
                            onReleased: function(mouse) { root.endHead(mapToItem(scroll, mouse.x, 0).x) }
                            onCanceled: root.cancelHead()
                        }
                        Repeater {
                            model: lane.modelData.clips
                            delegate: Rectangle {
                                id: clipBox
                                required property var modelData
                                x: modelData.start / root.ticks * root.scalePx
                                width: Math.max(2, modelData.duration / root.ticks * root.scalePx)
                                y: 8; height: root.laneHeight-16; radius: 4
                                color: lane.modelData.locked ? "#515666" :
                                       lane.modelData.hidden || lane.modelData.muted ? "#394858" :
                                       lane.modelData.type === "video" ? "#365f9a" : "#28634f"
                                property bool selected: !!editor && editor.selectedIds.indexOf(modelData.id) >= 0
                                property var covered: root.coveredInterval(modelData, lane.index)
                                Rectangle {
                                    x: clipBox.covered[0]/root.ticks*root.scalePx
                                    width: clipBox.covered[1]/root.ticks*root.scalePx
                                    height: parent.height
                                    visible: width > 0
                                    color: "#b86b36"
                                    border.color: "#f8c46b"
                                    opacity: 0.8
                                }
                                opacity: root.gestureMoved && !root.gestureCopy && root.gestureClips.some(c => c.id === modelData.id) ? 0.3 : 1
                                border.width: selected ? 2 : 1
                                border.color: selected ? "#f8c46b" : "#65849f"
                                clip: true
                                Label {
                                    visible: !root.automationMode
                                    anchors.centerIn: parent
                                    width: Math.max(0, parent.width - 18)
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                    text: clipBox.modelData.label
                                    color: "white"
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    acceptedButtons: Qt.RightButton
                                    enabled: !root.automationMode
                                    z: 3
                                    onClicked: function(mouse) {
                                        if (!root.idleGesture) return
                                        if (!clipBox.selected) editor.select(clipBox.modelData.id, false)
                                        clipMenu.openOn(lane.modelData.id)
                                    }
                                }
                                MouseArea {
                                    id: body
                                    objectName: "clipBody_" + clipBox.modelData.id
                                    enabled: !root.automationMode && !lane.modelData.locked
                                    anchors.fill: parent
                                    anchors.leftMargin: Math.min(7, parent.width/3)
                                    anchors.rightMargin: Math.min(7, parent.width/3)
                                    property bool multi
                                    onPressed: function(mouse) {
                                        multi = (mouse.modifiers & Qt.ControlModifier) !== 0
                                        let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                        root.beginGesture("move", clipBox.modelData.id, pos.x, pos.y, (mouse.modifiers & Qt.AltModifier) !== 0)
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (pressed) {
                                            let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                            root.updateGesture(pos.x, pos.y)
                                        }
                                    }
                                    onReleased: function(mouse) {
                                        let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                        root.finishGesture(pos.x, pos.y, multi)
                                    }
                                    onCanceled: root.cancelGesture()
                                    cursorShape: Qt.SizeAllCursor
                                }
                                Loader {
                                    id: envelopeLoader
                                    active: root.automationMode
                                    anchors.fill: parent
                                    z: 4
                                    sourceComponent: Component {
                                        ClipEnvelope {
                                            clipData: clipBox.modelData
                                            locked: lane.modelData.locked
                                            parameter: lane.modelData.type === "video" ?
                                                root.videoParameters[videoParam.currentIndex] : root.audioParameters[audioParam.currentIndex]
                                        }
                                    }
                                }
                                Repeater {
                                    model: root.automationMode ? [] : ["left", "right"]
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
                                            enabled: !root.automationMode && !lane.modelData.locked
                                            cursorShape: Qt.SizeHorCursor
                                            onPressed: function(mouse) {
                                                let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                                root.beginGesture(grip.modelData, clipBox.modelData.id, pos.x, pos.y, false)
                                            }
                                            onPositionChanged: function(mouse) {
                                                if (pressed) {
                                                    let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                                    root.updateGesture(pos.x, pos.y)
                                                }
                                            }
                                            onReleased: function(mouse) {
                                                let pos = mapToItem(scroll.contentItem, mouse.x, mouse.y)
                                                root.finishGesture(pos.x, pos.y, false)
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
                        y: 44 + root.ghostLane(modelData)*root.laneHeight
                        width: Math.max(2, root.ghostDuration(modelData)/root.ticks*root.scalePx)
                        height: root.laneHeight-16
                        radius: 4
                        z: 4
                        color: modelData.type === "video" ? "#4879b4" : "#347f65"
                        border.width: 2
                        border.color: root.gestureError || root.ghostDuration(modelData) < root.frameTicks ? "#ff808e" : "#f8c46b"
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
                Item {
                    id: head
                    z: 6
                    x: root.headX-15
                    y: 0
                    width: 31
                    height: root.timelineHeight
                    Rectangle {
                        x: 14
                        y: 29
                        width: 3
                        height: parent.height-y
                        color: root.rulerPreview >= 0 ? "#ffb0b9" : "#ff808e"
                    }
                    Rectangle {
                        x: 2
                        width: 27
                        height: 29
                        radius: 5
                        color: root.rulerPreview >= 0 ? "#ffb0b9" : "#ff808e"
                        Label {
                            anchors.centerIn: parent
                            text: "▼"
                            color: "#10141c"
                            font.pixelSize: 15
                        }
                    }
                    MouseArea {
                        objectName: "playheadHandle"
                        x: 0
                        width: 31
                        height: 36
                        cursorShape: Qt.SizeHorCursor
                        onPressed: function(mouse) { root.beginHead(mapToItem(scroll, mouse.x, 0).x, true) }
                        onPositionChanged: function(mouse) { if (pressed) root.updateHead(mapToItem(scroll, mouse.x, 0).x) }
                        onReleased: function(mouse) { root.endHead(mapToItem(scroll, mouse.x, 0).x) }
                        onCanceled: root.cancelHead()
                    }
                    MouseArea {
                        objectName: "playheadLine"
                        enabled: !root.automationMode
                        x: 9
                        y: 36
                        width: 13
                        height: parent.height-y
                        cursorShape: Qt.SizeHorCursor
                        onPressed: function(mouse) {
                            if (mouse.modifiers & Qt.AltModifier) {
                                mouse.accepted = false
                                return
                            }
                            root.beginHead(mapToItem(scroll, mouse.x, 0).x, true)
                        }
                        onPositionChanged: function(mouse) { if (pressed) root.updateHead(mapToItem(scroll, mouse.x, 0).x) }
                        onReleased: function(mouse) { root.endHead(mapToItem(scroll, mouse.x, 0).x) }
                        onCanceled: root.cancelHead()
                    }
                }
            }
        }
        Label {
            id: statusLine
            text: root.gestureError || (root.gestureOverlapCount > 0 ?
                  "Écrasement : " + root.gestureOverlapCount + " clip(s) rogné(s) ou remplacé(s), sans décalage" :
                  root.gestureCopy && root.gestureMoved ? "Copie · relâcher pour dupliquer" : (editor ? editor.status : ""))
            color: root.gestureError ? "#ff808e" : root.gestureOverlapCount > 0 ? "#f8c46b" : "#e5eaf2"
            Layout.fillWidth: true; wrapMode: Text.Wrap
        }
    }
}
