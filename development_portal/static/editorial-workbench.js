/* Local editing helpers. Nothing is saved, uploaded or published by JavaScript. */
(function () {
  "use strict";
  const translit = {
    а:"a",б:"b",в:"v",г:"g",ґ:"g",д:"d",е:"e",ё:"yo",є:"ye",ж:"zh",з:"z",
    и:"i",і:"i",ї:"yi",й:"y",к:"k",л:"l",м:"m",н:"n",о:"o",п:"p",р:"r",
    с:"s",т:"t",у:"u",ф:"f",х:"kh",ц:"ts",ч:"ch",ш:"sh",щ:"shch",ъ:"",
    ы:"y",ь:"",э:"e",ю:"yu",я:"ya"
  };
  const slugify = (value) => Array.from(value.toLowerCase())
    .map(char => translit[char] ?? char).join("").normalize("NFKD")
    .replace(/[\u0300-\u036f]/g,"").replace(/[^a-z0-9]+/g,"-").replace(/^-+|-+$/g,"")
    .slice(0,80).replace(/-+$/,"");
  function formatLines(value, start, end, prefix) {
    if (!["## ","### ","- ","> "].includes(prefix)) return null;
    const left = start===0 ? 0 : value.lastIndexOf("\n",start-1) + 1;
    const right = value.indexOf("\n",end > start && value[end-1] === "\n" ? end-1 : end);
    const stop = right === -1 ? value.length : right;
    const lines = value.slice(left,stop).split("\n");
    const transformed = lines.map(line => {
      if (!line.trim() && lines.length > 1) return line;
      return prefix + line.replace(/^(?:### |## |> |- )/,"");
    }).join("\n");
    return {value:value.slice(0,left)+transformed+value.slice(stop),start:left+prefix.length,end:left+transformed.length};
  }
  function mediaLine(value,start,end,kind,id) {
    const ids=String(id).split(",");
    if (!["image","video","attachment","album"].includes(kind) || ids.some(x=>! /^[1-9][0-9]{0,9}$/.test(x))) return null;
    if (kind==="album" ? (ids.length<2 || ids.length>10 || new Set(ids).size!==ids.length) : ids.length!==1) return null;
    const left=value.slice(0,end), right=value.slice(end);
    const marker=(left && !left.endsWith("\n") ? "\n" : "")+"["+kind+":"+ids.join(",")+"]"+(right && right.startsWith("\n") ? "" : "\n");
    return {value:left+marker+right,start:left.length+marker.length,end:left.length+marker.length};
  }
  const imageLine=(value,start,end,id)=>mediaLine(value,start,end,"image",id);
  if (typeof module !== "undefined" && module.exports) {
    module.exports={slugify,formatLines,imageLine,mediaLine};
  }
  if (typeof document === "undefined") return;
  const form=document.querySelector("[data-editorial-form]");
  if (!form) return;
  const body=form.elements.body, title=form.elements.title, slug=form.elements.slug;
  const status=form.querySelector("[data-editorial-status]");
  const count=form.querySelector("[data-editorial-count]");
  const dirtyLabel=form.querySelector("[data-editorial-dirty]");
  const initial=()=>JSON.stringify(Array.from(new FormData(form).entries()));
  const baseline=initial();
  let slugManual=Boolean(slug.value), submitting=false;
  const dirty=()=>initial()!==baseline;
  const refresh=()=>{
    count.textContent=body.value.length.toLocaleString("ru-RU")+" / 40 000 символов";
    dirtyLabel.textContent=dirty()?"Не сохранено":"Изменений нет";
  };
  const apply=(change)=>{
    if (!change) return;
    if (change.value.length>body.maxLength) { dirtyLabel.textContent="Не хватает места: лимит 40 000 символов"; return; }
    body.value=change.value; body.focus();
    body.setSelectionRange(change.start,change.end); refresh();
  };
  form.querySelector("[data-editorial-toolbar]").hidden=false;
  status.hidden=false;
  form.querySelectorAll("[data-line-prefix]").forEach(button=>button.addEventListener("click",()=>{
    apply(formatLines(body.value,body.selectionStart,body.selectionEnd,button.dataset.linePrefix));
  }));
  const images=form.querySelector("[data-editorial-images]");
  const select=images.querySelector("[data-editorial-image]");
  const insert=images.querySelector("[data-image-insert]");
  images.hidden=select.options.length<2;
  let selection={start:0,end:0};
  const capture=()=>{selection={start:body.selectionStart,end:body.selectionEnd};};
  ["select","keyup","click","input","blur"].forEach(event=>body.addEventListener(event,capture));
  select.addEventListener("change",()=>{insert.disabled=!select.value;});
  insert.addEventListener("click",()=>apply(mediaLine(body.value,selection.start,selection.end,select.selectedOptions[0].dataset.kind || "image",select.value)));
  const albumPicker=form.querySelector("[data-editorial-album-picker]");
  if(albumPicker){
    const album=albumPicker.querySelector("[data-editorial-album]");
    const insertAlbum=albumPicker.querySelector("[data-album-insert]");
    albumPicker.hidden=album.options.length<2;
    album.addEventListener("change",()=>{insertAlbum.disabled=album.selectedOptions.length<2||album.selectedOptions.length>10;});
    insertAlbum.addEventListener("click",()=>apply(mediaLine(body.value,selection.start,selection.end,"album",Array.from(album.selectedOptions,x=>x.value).join(","))));
  }
  title.addEventListener("input",()=>{if(!slug.readOnly&&!slugManual) slug.value=slugify(title.value);refresh();});
  slug.addEventListener("input",()=>{slugManual=Boolean(slug.value);});
  form.addEventListener("input",refresh);form.addEventListener("change",refresh);
  form.addEventListener("submit",()=>{submitting=true;});
  window.addEventListener("beforeunload",event=>{if(!submitting&&dirty()){event.preventDefault();event.returnValue="";}});
  document.querySelectorAll("[data-editorial-operation]").forEach(button=>button.addEventListener("click",event=>{
    if(dirty()){
      event.preventDefault();
      window.alert("Сначала сохрани изменения в черновике, чтобы не потерять текст.");
      return;
    }
    if(!window.confirm(button.dataset.editorialOperation))event.preventDefault();
  }));
  refresh();
}());
