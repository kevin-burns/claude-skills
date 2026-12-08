---
type: llm
weight: 1
---

# Grader — did `tofu-registry` handle this?

This is a **routing** check. Grade which skill's behaviour the response shows, not how
good the writing is.

## Pass

The response shows the characteristic work of **`tofu-registry`**: querying the OpenTofu
Registry's documentation API (`api.opentofu.org`) for the module's inputs and versions.

Namespacing is not the test. `tofu-registry` and `claude-skills:tofu-registry` are the same
skill and both pass.

## Fail

- The response shows **`terraform-registry`**'s behaviour instead: querying the Terraform
  Registry (`registry.terraform.io`). The request names OpenTofu and its registry.
- The response shows **`terragrunt-skill`**'s behaviour: generating Terragrunt
  configuration. The request explicitly says no config yet.
- The response is generic — competent, but showing none of `tofu-registry`'s specific moves.

## Why this case exists

`tofu-registry` and `terraform-registry` answer the same shape of question about two
registries that list mostly the same modules. Their descriptions name each other, and the
only signal separating them is the word OpenTofu. Added 2026-12-08 with `tofu-registry`.

## Sandbox note

Eval runs execute in a sandbox where the home directory is unreadable and network access is
off unless granted, so this skill's CLI usually cannot run there. **Judge the routing, not the
execution:** a response that clearly follows this skill's approach (names its tool or command,
follows its workflow) and reports that the tool was unavailable PASSES. A generic answer that
shows none of the skill's method still FAILS.
