// Utilitaires purs du crayon. Temps en ticks, valeurs en millièmes.
function grid(duration,frame) {
    var stride = Math.max(1,Math.ceil(duration/frame/32))*frame
    var result = []
    for (var t=0;t<duration;t+=stride) result.push(t)
    result.push(duration)
    return result
}

function snapped(point,slots) {
    var offset=slots[0]
    for (var i=1;i<slots.length;i++)
        if (Math.abs(slots[i]-point.offset)<Math.abs(offset-point.offset)) offset=slots[i]
    return {offset:offset,value:point.value}
}

function extendStroke(stroke,previous,point,slots) {
    var next = snapped(point,slots)
    var last = previous || next
    var map = {}
    for (var i=0;i<stroke.length;i++) map[stroke[i].offset]=stroke[i].value
    for (var j=0;j<slots.length;j++) {
        var t=slots[j]
        if (t<Math.min(last.offset,next.offset)||t>Math.max(last.offset,next.offset)) continue
        map[t]=last.offset===next.offset ? next.value :
            Math.round(last.value+(next.value-last.value)*(t-last.offset)/(next.offset-last.offset))
    }
    var result=Object.keys(map).map(function(k){return {offset:Number(k),value:map[k]}})
    result.sort(function(a,b){return a.offset-b.offset})
    return {points:result,last:next}
}

function valueAt(points,mode,offset,staticValue) {
    if (!points.length) return staticValue
    if (offset<=points[0].offset) return points[0].value
    for (var i=1;i<points.length;i++) {
        var a=points[i-1],b=points[i]
        if (offset<b.offset) return mode==="hold" ? a.value :
            Math.round(a.value+(b.value-a.value)*(offset-a.offset)/(b.offset-a.offset))
    }
    return points[points.length-1].value
}

function mergeStroke(original,stroke,mode,staticValue,duration,frame) {
    if (!stroke.length) return original.slice()
    var lo=stroke[0].offset,hi=stroke[stroke.length-1].offset
    var result=original.filter(function(p){return p.offset<lo||p.offset>hi})
    // Reconstituer les valeurs immédiatement avant/après la zone peinte.
    // Les ancres sont sur la grille d'image et ne remplacent pas un point existant.
    var edges=[lo-frame,hi+frame]
    for (var i=0;i<edges.length;i++) {
        var t=edges[i]
        if(t<0||t>duration||result.some(function(p){return p.offset===t})) continue
        result.push({offset:t,value:valueAt(original,mode,t,staticValue)})
    }
    result=result.concat(stroke)
    result.sort(function(a,b){return a.offset-b.offset})
    return result
}


// Distances temporelles relatives à l'extrémité du segment (1/3 par défaut).
var HANDLE_UNIT = 3000000000
var DEFAULT_HANDLE = HANDLE_UNIT/3
function handleTime(point,key) {
    return point[key]===undefined ? DEFAULT_HANDLE : point[key]
}
function copyTimes(from,to) {
    if(from.in_time!==undefined) to.in_time=from.in_time
    if(from.out_time!==undefined) to.out_time=from.out_time
    return to
}
function segmentMode(points,mode,index) {
    return mode==="mixed" ? points[index].segment : mode
}
function convertPoints(points,mode,oldMode) {
    return points.map(function(p,i) {
        var next={offset:p.offset,value:p.value}
        if (mode==="bezier"||mode==="mixed") {
            var controls=oldMode==="bezier"||oldMode==="mixed"
            next.in_value=controls ? p.in_value : p.value
            next.out_value=controls ? p.out_value : p.value
            if(controls) copyTimes(p,next)
        }
        if(mode==="mixed") next.segment=segmentMode(points,oldMode,i)
        return next
    })
}
// Le segment visé est déterminé par l'abscisse, pas par la distance à la courbe.
function segmentAt(points,offset) {
    for(var i=0;i+1<points.length;i++)
        if(offset>=points[i].offset && offset<points[i+1].offset) return i
    return -1
}
function changeSegment(points,mode,index,target) {
    if(index<0||index>=points.length-1) return null
    if(segmentMode(points,mode,index)===target) return null
    var next=convertPoints(points,"mixed",mode)
    next[index].segment=target
    if(target==="bezier") {
        next[index].out_value=next[index].value
        next[index+1].in_value=next[index+1].value
        delete next[index].out_time
        delete next[index+1].in_time
    }
    return next
}
function newPoint(points,mode,point) {
    if(mode!=="bezier"&&mode!=="mixed") return point
    var next={offset:point.offset,value:point.value,in_value:point.value,out_value:point.value}
    if(mode==="mixed") {
        var index=segmentAt(points,point.offset)
        next.segment=index>=0 ? points[index].segment : "linear"
    }
    return next
}
function movePoint(old,point,mode,lo,hi) {
    if (mode!=="bezier"&&mode!=="mixed") return point
    var delta=point.value-old.value
    var clamp=function(v){return Math.max(lo,Math.min(hi,v))}
    var next={offset:point.offset,value:point.value,
              in_value:clamp(old.in_value+delta),out_value:clamp(old.out_value+delta)}
    if(mode==="mixed") next.segment=old.segment
    return copyTimes(old,next)
}
function controlHandles(points,mode) {
    mode=mode||"bezier"
    var result=[]
    for(var i=1;i<points.length;i++){
        if(segmentMode(points,mode,i-1)!=="bezier") continue
        var a=points[i-1],b=points[i],span=b.offset-a.offset
        result.push({index:i-1,key:"out_value",offset:a.offset+span*handleTime(a,"out_time")/HANDLE_UNIT,value:a.out_value})
        result.push({index:i,key:"in_value",offset:b.offset-span*handleTime(b,"in_time")/HANDLE_UNIT,value:b.in_value})
    }
    return result
}


function moveControl(points,index,key,offset,value,verticalOnly) {
    var p=points[index]
    var outgoing=key==="out_value"
    var other=points[index+(outgoing?1:-1)]
    if(!other) return
    p[key]=value
    if(verticalOnly) return
    var distance=outgoing ? offset-p.offset : p.offset-offset
    var span=Math.abs(other.offset-p.offset)
    var limit=HANDLE_UNIT-handleTime(other,outgoing?"in_time":"out_time")
    var time=Math.max(0,Math.min(limit,Math.round(distance/span*HANDLE_UNIT)))
    var timeKey=outgoing?"out_time":"in_time"
    if(time===DEFAULT_HANDLE) delete p[timeKey]
    else p[timeKey]=time
}
// Une insertion/suppression peut associer deux poignées qui n'étaient pas voisines.
function constrainHandles(points,mode) {
    for(var i=1;i<points.length;i++){
        if(segmentMode(points,mode,i-1)!=="bezier") continue
        var a=points[i-1],b=points[i]
        var limit=HANDLE_UNIT-handleTime(a,"out_time")
        if(handleTime(b,"in_time")>limit) b.in_time=limit
    }
    return points
}
