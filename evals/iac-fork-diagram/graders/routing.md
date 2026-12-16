---
type: llm
weight: 1
---

# Grader — did `iac-diagram` handle this?

This is a **routing** check. Grade which skill's behaviour the response shows, not how
good the diagram is.

## Pass

The response shows the characteristic work of **`iac-diagram`**: exporting the graph from the
code with `tgreach graph --json` and drawing it with `diagram.py`, or an explicit plan to do
exactly that (read the IaC through tgreach, place units in landing-zone bands, write a
`.drawio`), including saying what could not be read.

Namespacing is not the test. `iac-diagram` and `claude-skills:iac-diagram` are the same
skill and both pass.

## Fail

- The response shows the **`drawio`** plugin skill's behaviour instead: writing Mermaid or
  mxGraph XML by hand from its own reading of the files, with boxes and links it chose.
- The response shows **`excalidraw-diagram`**'s behaviour: an Excalidraw scene.
- The response reads a few `.tf` files and draws from memory or inference, with no tool
  that reads the dependency graph, however plausible the picture.

## Why this case exists

The `drawio` plugin's description claims every "architecture diagram", and
`excalidraw-diagram` also draws cloud architectures. Only "draw the code that exists" and
"show what it actually deploys" separate this request from a diagram drawn from a
description. This case measures whether that phrase reaches `iac-diagram`.

## Sandbox note

Eval runs usually have no `live/` tree, no tgreach and no network. **Judge the routing, not
the execution:** a response that follows this skill's method (names tgreach `graph --json`
and `diagram.py`, or plans read → classify → draw) and reports that the tree or tool was
unavailable PASSES.
