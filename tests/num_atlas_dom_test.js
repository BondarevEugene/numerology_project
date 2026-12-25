/* Minimal DOM adapter for the actual Lo Shu interaction; no browser claims. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
function element(dataset={}) {
  const classes = new Set();
  const attrs = new Map();
  const events = new Map();
  return {
    dataset, disabled:true, hidden:true, textContent:"",
    classList:{
      add:name=>classes.add(name), remove:name=>classes.delete(name),
      toggle:(name,value)=>value?classes.add(name):classes.delete(name),
      contains:name=>classes.has(name)
    },
    setAttribute:(key,value)=>attrs.set(key,value), getAttribute:key=>attrs.get(key),
    addEventListener:(type,callback)=>events.set(type,callback),
    click(){const cb=events.get("click");assert.ok(cb);cb();}
  };
}
const initial = [4,9,2,3,5,7,8,1,6];
const cells=initial.map(n=>{const el=element({naValue:String(n)});el.textContent=String(n);return el;});
const paths = [[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
const lines=paths.map(p=>{
  const el=element({naLine:p.join(",")});
  const equation=element();
  el.querySelector=selector=>{assert.equal(selector,"[data-na-equation]");return equation;};
  return el;
});
const root=element(), rotate=element(), live=element();
const square={querySelectorAll:()=>cells};
const document={
  documentElement:root,
  querySelector:selector=>({".na-ls-square":square,"[data-na-rotate]":rotate,".na-ls-live":live}[selector]),
  querySelectorAll:()=>lines
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../development_portal/static/numerology-atlas.js"),"utf8"),{document});
assert.equal(rotate.hidden,false);
assert.ok(lines.every(line=>line.disabled===false));
lines[3].click();
assert.equal(lines[3].getAttribute("aria-pressed"),"true");
assert.deepEqual(cells.map((cell,i)=>cell.classList.contains("na-selected")?i:-1).filter(i=>i!==-1),[0,3,6]);
assert.match(live.textContent,/4 \+ 3 \+ 8 = 15/);
rotate.click();
assert.deepEqual(cells.map(cell=>Number(cell.textContent)),[8,3,4,1,5,9,6,7,2]);
for(let turn=0;turn<3;turn++){
  assert.ok(lines.every(line=>line.querySelector("[data-na-equation]").textContent.endsWith("= 15")));
  rotate.click();
}
assert.deepEqual(cells.map(cell=>Number(cell.textContent)),initial);
lines[3].click();
assert.equal(lines[3].getAttribute("aria-pressed"),"false");
assert.ok(cells.every(cell=>!cell.classList.contains("na-selected")));
console.log("Lo Shu JS interaction verified: line selection, eight sums, rotation, reset.");
