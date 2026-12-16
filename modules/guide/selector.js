"use strict";

// This page has no host or guest transport. Only Copy writes outside the page.
const $ = id => document.getElementById(id);
const data = JSON.parse($("catalog").textContent);
const shapes = @SHAPES@;
const previews = @PHOTOS@;
const zoom = $("zoom");
$("closePhoto").addEventListener("click",()=>zoom.close());
zoom.addEventListener("close",()=>zoom.querySelector("img")?.remove());
const steam=data.controller.id==="steam";
const colors = steam?{Work:"#6bc7ff",Sites:"#93e5e0",Play:"#ffae75",Create:"#b9c9ff"}:{Work:"#82e8ef",Sites:"#c5b6ff",Play:"#92e6b9",Create:"#ffca87"};
const direction = {ArrowUp:"↑",ArrowDown:"↓",ArrowRight:"→",ArrowLeft:"←"};
const names = data.controller.labels;
let prefix = "", focusSide = "L", query = "", speechText = "Hello", musicText = "Warm jazz";
const rail = $("choice");
const sub = $("description");
const grid = $("grid");
const all = [];
const families = data.chapters;
const groups = new Map();
const topics = new Map();
const lookup = new Map();
const routes = new Map();
const esc = text => String(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const track = (item,topic) => {
    const entry = {...item,find:(item.cmd+" "+item.title+" "+topic).toLowerCase()};
    lookup.set(entry.buttons,entry);
    routes.set('#fixture/'+entry.path,entry.buttons);
    all.push(entry);
};
data.shortcuts.forEach(s => track(s,"quick"));
for (const chapter of families) {
    groups.set(chapter.buttons[0],chapter.group);
    track(chapter.menu,chapter.name);
    chapter.controls.forEach(item=>track(item,chapter.name));
    for (const section of chapter.sections) {
        topics.set(section.buttons,section.name);
        section.rows.forEach(item=>track(item,chapter.name+" "+chapter.group+" "+section.name));
    }
}
$("count").textContent = data.count+" fixtures";
document.querySelectorAll(".chooser button").forEach(b=>b.style.setProperty("--c",data.focus[b.dataset.key]));

function seq(keys) {
    const alt=Array.from(keys,key=>names[key]||key).join(", ");
    return '<span class="seq" aria-label="'+alt+'">'+ Array.from(keys,k=>
        '<kbd class="cap" title="'+names[k]+'" data-val="'+k+'">'+shapes[k]+'</kbd>').join("")+'</span>';
}
function button(item,chapter=false) {
    return '<button type="button" class="entry'+(prefix===item.buttons?' chosen':'')+'" data-route="'+item.buttons+'">'+
        seq(item.buttons)+'<span class="copytext"><code>'+esc(chapter?"."+item.key:item.cmd)+'</code><small>'+
        esc(chapter?item.name:item.title)+'</small></span>'+
        (chapter?'<span class="counter">'+item.count+'</span>':'')+'</button>';
}
function block(label,route,items,chapter=false,tint="") {
    const heading=route?'<button data-route="'+route+'">'+seq(route)+esc(label)+'</button>':esc(label);
    return '<section class="group" '+(tint?'style="--group:'+tint+'"':'')+'><h3>'+heading+'</h3>'+items.map(e=>button(e,chapter)).join("")+'</section>';
}
function action(label,route) {
    return '<button class="action" data-route="'+route+'">'+esc(label)+'</button>';
}
function ticket(item,chapter) {
    let title="",body="",extra="";
    const side=focusSide==="L"?"Left":"Right";
    $("focusHelp").textContent = "Mark "+side+" here, then click its SSH pane or use Alt + "+side+". Input stays in the guide.";
    for (const b of document.querySelectorAll(".chooser button")) b.setAttribute("aria-pressed",b.dataset.key===focusSide);
    for (const button of document.querySelectorAll("svg .key")) {
        button.classList.toggle("on",[focusSide,prefix.slice(-1)].includes(button.dataset.key));
    }
    if (item) {
        title=item.title;
        const tts=item.cmd.startsWith(".tts ") && item.cmd!==".tts list";
        if(tts) {
            const music=item.path.startsWith("tts/music");
            const hint=music?"Describe the music":"Text to speak";
            extra+='<input maxlength="240" value="'+esc(music?musicText:speechText)+'" aria-label="'+hint+'" id="say" placeholder="'+hint+'">';
        }
        extra+='<code id="prompt"></code><button id="copy" class="action copy">Copy command</button>';
        extra+='<a class="permalink" href="#fixture/'+item.path+'">Permanent link · '+item.path+'</a>';
        if(item.role && item.role!==side.toLowerCase()) {
            body='<strong class="attn">Choose '+esc(item.role)+' manually for this view.</strong>';
        } else {
            body=esc(chapter?chapter.tip:"Enter this command in your focused Codex pane.");
        }
    } else if (!prefix) {
        title="Pick a direction";
        body="Select a family in the index or press the D-pad, then A, B, X or Y. Follow the buttons in order.";
        extra='<div class="actions">'+action("Try .js orchard","←XAA")+action("Open lists","ZA")+'</div>';
    } else {
        title=topics.get(prefix)||chapter?.name||groups.get(prefix)||"Quick access";
        body=chapter?esc(chapter.tip):"Pick an entry or press the next button in its sequence.";
        if (chapter) extra='<div class="actions">'+action("List commands",chapter.menu.buttons)+chapter.controls.map(c=>action(c.cmd.split(" ")[1],c.buttons)).join("")+'</div>';
    }
    rail.innerHTML='<div class="bar"><span class="caps">'+(item?"Command":"Selector")+'</span>'+seq(prefix)+'</div><h3>'+esc(title)+'</h3><p class="sub">'+body+'</p>'+extra;
    if(item) {
        if(Object.hasOwn(previews,item.path)){
            const preview=document.createElement("button");
            preview.className="sample";
            const photo=new Image();
            photo.alt=item.title+" · guest window";
            photo.src="data:image/jpeg;base64,"+previews[item.path];
            const caption=document.createElement("span");
            caption.textContent="Enlarge fixture preview";
            preview.append(photo,caption);
            preview.addEventListener("click",()=>{
                if(typeof zoom.showModal!=="function") return;
                $("zoomName").textContent=item.cmd;
                zoom.append(photo.cloneNode());
                zoom.showModal();
            });
            rail.append(preview);
        }
        const update=()=>{
            const say=$("say");
            let command=item.cmd;
            if(say) {
                if(item.path.startsWith("tts/music")) musicText=say.value;
                else speechText=say.value;
                command=item.cmd.split(" ",2).join(" ")+" "+say.value.trim();
            }
            $("prompt").textContent=command;
            $("copy").disabled=!!say && !say.value.trim();
            $("copy").textContent="Copy command";
        };
        if($("say")) $("say").addEventListener("input",update);
        update();
        $("copy").addEventListener("click",copy);
    }
}

async function copy() {
    let good=false;
    const label=$("copy");
    const node=$("prompt");
    if(navigator.clipboard?.writeText) {
        try {await navigator.clipboard.writeText(node.textContent);good=true;}catch{}
    }
    if(!good) {
        const range=document.createRange(),sel=getSelection();
        range.selectNodeContents(node);sel.removeAllRanges();sel.addRange(range);
        try{good=document.execCommand("copy");}catch{}
    }
    label.textContent=good?"Copied":"Select text and press Ctrl+C";
}

function render() {
    const chapter = families.find(c=>prefix.startsWith(c.buttons));
    const item = lookup.get(prefix);
    $("edition").href=$("edition").dataset.base+(item?"#fixture/"+item.path:"");
    const group = groups.get(prefix[0]);
    const search = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const title = $("title");
    const crumbs=$("crumbs");
    crumbs.innerHTML="";
    $("all").hidden=!prefix && !search.length;
    $("back").disabled=!prefix && !search.length;
    grid.classList.toggle("full", !!chapter || prefix.startsWith("Z") || search.length>0);
    ticket(item,chapter);
    if(search.length) {
        const matches=all.filter(e=>search.every(word=>e.find.includes(word)));
        title.textContent=matches.length+" matches";
        sub.textContent=matches.length?"Choose a command to view its sequence.":"Check the spelling or search for another topic.";
        grid.innerHTML=matches.map(e=>button(e)).join("");
        return;
    }
    if(prefix) crumbs.innerHTML=action("Index","")+(group?action(group,prefix[0]):"")+(chapter?action("."+chapter.key,chapter.buttons):"");
    if(prefix.startsWith("Z")) {
        title.textContent="Quick access";
        sub.textContent="Use "+names.Z+" followed by a button for the directory or guide.";
        grid.innerHTML=block("Shortcuts","",data.shortcuts);
    } else if(chapter) {
        title.textContent="."+chapter.key+"  /  "+chapter.name;
        sub.textContent=chapter.summary;
        const short=[chapter.menu,...chapter.controls].filter(e=>e.buttons.startsWith(prefix));
        const sections=chapter.sections.map(section=>{
            const found=section.rows.filter(e=>e.buttons.startsWith(prefix));
            return found.length?block(section.name,section.buttons,found,false,colors[group]):"";
        });
        grid.innerHTML=(short.length?block("Family controls","",short):"")+sections.join("");
    } else {
        title.textContent=group||"All families";
        sub.textContent=group?"Choose the next face button.":"16 families. Choose a command by name or follow its "+data.controller.title+" buttons.";
        grid.innerHTML=Array.from(groups,([k,name])=>prefix && prefix!==k?"":block(name,k,families.filter(c=>c.group===name),true,colors[name])).join("");
    }
}
function remember(route) {
    const item=lookup.get(route);
    const hash=item?"#fixture/"+item.path:"";
    if(location.hash!==hash) {
        // Sample arguments, focus and search text never belong in a shared URL.
        history.replaceState(null,"",location.href.split("#")[0]+hash);
    }
}
function follow() {
    const route=routes.get(location.hash);
    prefix=route||""; query=""; $("search").value="";
    render();
    if(!route && location.hash) sub.textContent="Unknown fixture link. Select a family below.";
    window.scrollTo(0,0);
}
function choose(route) {
    if(route && !all.some(e=>e.buttons.startsWith(route))) return;
    remember(route);
    prefix=route; query="";$("search").value="";
    render();
    window.scrollTo(0,0);
}
function press(key) {
    if (key==="L" || key==="R") {
        focusSide=key;render();
    } else if(key==="Start") choose("");
    else if(key==="Back") choose(prefix.slice(0,-1));
    else {
        let next=prefix+key;
        if(lookup.has(prefix)) next=key;
        if(!all.some(e=>e.buttons.startsWith(next))) {
            $("description").textContent="This button does not match here. Follow the next symbol or press Reset.";
            return;
        }
        choose(next);
    }
}
$("back").onclick=()=>press("Back");
$("search").addEventListener("input",e=>{query=e.target.value;prefix="";remember("");render();});
document.addEventListener("click",event=>{
    const b=event.target.closest("[data-route],[data-key]");
    if(!b)return;
    if(b.hasAttribute("data-route"))choose(b.dataset.route);
    else press(b.dataset.key);
});
document.addEventListener("keydown",event=>{
    if(event.repeat||event.metaKey||event.ctrlKey||event.altKey)return;
    if(zoom.open)return;
    if(event.key==="Escape"){event.preventDefault();event.target.blur();choose("");return;}
    if(event.target.matches("input"))return;
    if(event.key==="/"){event.preventDefault();$("search").focus();return;}
    const control=event.target.closest("svg .key");
    const aliases=steam?{v:"Z",m:"Start"}:{};
    const key = control && ["Enter"," "].includes(event.key)
        ? control.dataset.key
        : aliases[event.key.toLowerCase()] || direction[event.key] ||
            (event.key==="Backspace" ? "Back" : event.key.toUpperCase());
    if(key==="Back"||key==="Start"||/^[ABXYZLR↑←→↓]$/.test(key)){event.preventDefault();press(key);}
});
window.addEventListener("hashchange",follow);
follow();
