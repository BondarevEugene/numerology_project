"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const listeners = {};
let focused = false, scrolled = false, reset = false, invalid = false;
const summary = {focus() { focused = true; }};
const cancel = {addEventListener(_, fn) { listeners.cancel = fn; }};
const form = {reset() { reset = true; }, querySelector() { return invalid ? {} : null; }};
const editor = {
  open: false,
  querySelector(selector) {
    return {"form": form, "summary": summary, "[data-lab-cancel]": cancel}[selector] || null;
  },
  scrollIntoView() { scrolled = true; }
};
const link = {addEventListener(_, fn) { listeners.open = fn; }};
const document = {
  getElementById() { return editor; },
  querySelectorAll() { return [link]; }
};
vm.runInNewContext(fs.readFileSync("development_portal/static/life-spheres.js", "utf8"), {document});
function event(fields = {}) {
  return {prevented: false, preventDefault() { this.prevented = true; }, ...fields};
}
const open = event();
listeners.open(open);
assert(open.prevented && editor.open && focused && scrolled);
const abort = event();
listeners.cancel(abort);
assert(abort.prevented && !editor.open && reset);
const modified = event({ctrlKey: true});
listeners.open(modified);
assert(!modified.prevented && !editor.open);
invalid = true;
const retryCancel = event();
listeners.cancel(retryCancel);
assert(!retryCancel.prevented); // Standard GET clears server-side error and draft.
console.log("Life spheres inline editor tests passed.");
