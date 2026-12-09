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


// Les poignées ont un temps fixé à 1/3 et 2/3, seule leur valeur varie.
function convertPoints(points,mode,oldMode) {
    return points.map(function(p,i) {
        var next={offset:p.offset,value:p.value}
        if (mode==="bezier") {
            next.in_value=oldMode==="bezier" ? p.in_value : p.value
            next.out_value=oldMode==="bezier" ? p.out_value : p.value
        }
        return next
    })
}
function movePoint(old,point,mode,lo,hi) {
    if (mode!=="bezier") return point
    var delta=point.value-old.value
    var clamp=function(v){return Math.max(lo,Math.min(hi,v))}
    return {offset:point.offset,value:point.value,
            in_value:clamp(old.in_value+delta),out_value:clamp(old.out_value+delta)}
}
function controlHandles(points) {
    var result=[]
    for(var i=1;i<points.length;i++){
        var a=points[i-1],b=points[i],span=b.offset-a.offset
        result.push({index:i-1,key:"out_value",offset:a.offset+span/3,value:a.out_value})
        result.push({index:i,key:"in_value",offset:b.offset-span/3,value:b.in_value})
    }
    return result
}
