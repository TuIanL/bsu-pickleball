# P0-01 静态验证原始输出

固定候选 15f38d923392d918a4d1ceeec28d76edf85a6205；基线 d1b74f0c3ef46fc61fb0d0295dbc18f9ecfb8c08。baseline 日志在经 Git blob 校验的 main OpenSpec 树运行。证据提交的 Markdown 链接另行校对。

## version

~~~text
openspec --version
1.16.0

Exit Code: 0
~~~

## cli-help

~~~text
openspec validate --help
Usage: openspec validate [options] [item-name]

Validate changes and specs

Options:
  --all                     Validate all changes and specs
  --changes                 Validate all changes
  --specs                   Validate all specs
  --archived                Validate that archived changes have all tasks
                            completed (for pre-commit linting)
  --report <full|findings>  Select bulk report content: full|findings; combine
                            with --json for JSON
  --type <type>             Specify item type when ambiguous: change|spec
  --strict                  Enable strict validation mode
  --json                    Output validation results as JSON
  --concurrency <n>         Max concurrent validations (defaults to env
                            OPENSPEC_CONCURRENCY or 6)
  --no-interactive          Disable interactive prompts
  --store <id>              Store id to use as the OpenSpec root (a store is a
                            standalone OpenSpec repo you've registered)
  -h, --help                display help for command

Exit Code: 0
~~~

## status

~~~text
git status --short --branch
## codex/p0-01-preserve-recording-analysis-lineage...origin/codex/p0-01-preserve-recording-analysis-lineage [ahead 3]

Exit Code: 0
~~~

## fixed-head

~~~text
git rev-parse HEAD
15f38d923392d918a4d1ceeec28d76edf85a6205

Exit Code: 0
~~~

## format

~~~text
git diff --check ace691457 HEAD

Exit Code: 0
~~~

## changed-files

~~~text
git diff --name-status ace691457 HEAD
M	openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md
M	openspec/changes/preserve-recording-analysis-lineage/design.md
M	openspec/changes/preserve-recording-analysis-lineage/proposal.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-artifact-lineage/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-job-orchestration/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-task-management/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/library-analysis-start/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/library-item-workspace/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/specs/recording-analysis-bridge/spec.md
M	openspec/changes/preserve-recording-analysis-lineage/tasks.md

Exit Code: 0
~~~

## names-from-main

~~~text
git diff --name-status d1b74f0 HEAD
A	openspec/changes/preserve-recording-analysis-lineage/.openspec.yaml
A	openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md
A	openspec/changes/preserve-recording-analysis-lineage/design.md
A	openspec/changes/preserve-recording-analysis-lineage/proposal.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-artifact-lineage/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-job-orchestration/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/analysis-task-management/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/frontend-analysis-mode-creation/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/library-analysis-start/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/library-item-workspace/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/specs/recording-analysis-bridge/spec.md
A	openspec/changes/preserve-recording-analysis-lineage/tasks.md

Exit Code: 0
~~~

## target

~~~text
openspec validate preserve-recording-analysis-lineage --strict
Change 'preserve-recording-analysis-lineage' is valid

Exit Code: 0
~~~

## specs

~~~text
openspec validate --specs --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "specs",
    "returnedItems": 31,
    "totalItems": 214
  },
  "itemFindings": [
    {
      "id": "analysis-artifacts",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 4
    },
    {
      "id": "analysis-job-executor-dispatch",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    },
    {
      "id": "analysis-job-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "analysis-run-trace",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "capture-workflow",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[7].scenarios",
          "message": "Requirement \"双摄采集控制台\": scenario \"预览区根据轨道数自适应\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "cross-view-player-guidance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "frontend-capture-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "joint-view-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "live-coding-console",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "media-fragment-model",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0].scenarios",
          "message": "Requirement \"MediaFragment 持久化 + 双索引\": scenario \"Fragment 状态流转\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-analysis-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "multiview-analysis-result-composer",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[13]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[14]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-fused-player-overlay",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    },
    {
      "id": "multiview-global-player-roster",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "multiview-global-player-state",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-offline-refinement",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    },
    {
      "id": "multiview-online-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    },
    {
      "id": "multiview-player-association",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[8]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[15]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[16]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "multiview-player-trajectory-fusion",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-synchronized-analysis-clock",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "multiview-timing-authority",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "multiview-visual-acceptance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "next-tick-fast-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "performance-insights",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "player-display-diagnostics",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "recording-session-control",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "runtime-silent-failure-guardrails",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "stabilize-multiview-overlay-display",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[7]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "strengthen-multiview-cooperative-player-perception",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "video-overlay-hud",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "view-tracking-session",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    }
  ],
  "summary": {
    "totals": {
      "items": 214,
      "passed": 183,
      "failed": 31
    },
    "byType": {
      "spec": {
        "items": 214,
        "passed": 183,
        "failed": 31
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/git-checkout",
    "source": "nearest"
  }
}

Exit Code: 1
~~~

## changes

~~~text
openspec validate --changes --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "changes",
    "returnedItems": 0,
    "totalItems": 6
  },
  "itemFindings": [],
  "summary": {
    "totals": {
      "items": 6,
      "passed": 6,
      "failed": 0
    },
    "byType": {
      "change": {
        "items": 6,
        "passed": 6,
        "failed": 0
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/git-checkout",
    "source": "nearest"
  }
}

Exit Code: 0
~~~

## archived

~~~text
openspec validate --archived --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "archived",
    "returnedItems": 17,
    "totalItems": 212
  },
  "itemFindings": [
    {
      "id": "2026-07-05-strengthen-automatic-calibration-diagnostics",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "2 incomplete tasks (10/12 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-07-08-add-dual-camera-sync-recording",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "40 incomplete tasks (0/40 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-07-09-improve-player-court-projection-reliability",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "15 incomplete tasks (35/50 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-07-13-fix-single-capture-live-timeline-and-stop-completion",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (33/34 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-07-17-refactor-navigation-and-capture-console",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "36 incomplete tasks (0/36 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-07-28-fix-orphan-recording-capture-take",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "3 incomplete tasks (18/21 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-07-31-player-identity-hard-lock",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (25/26 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-08-extract-reusable-view-tracking-session",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (25/26 completed)"
        }
      ],
      "durationMs": 4
    },
    {
      "id": "2026-08-10-showcase-mode-live-overlay",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "2 incomplete tasks (33/35 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-18-fix-joint-bootstrap-visual-gap",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "4 incomplete tasks (17/21 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-21-add-multiview-3d-ball-reconstruction",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (53/54 completed)"
        }
      ],
      "durationMs": 3
    },
    {
      "id": "2026-08-23-integrate-multiview-ball-analysis-display",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (39/40 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-23-multiview-progress-state-machine",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (20/21 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-24-fix-library-card-metadata-per-asset-independence",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "20 incomplete tasks (0/20 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-08-26-add-multiview-video-court-overlay",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (18/19 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-09-19-promote-match-state-segmentation-to-formal-analysis",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (31/32 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-09-27-condense-multiview-setup-steps",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (21/22 completed)"
        }
      ],
      "durationMs": 0
    }
  ],
  "summary": {
    "totals": {
      "items": 212,
      "passed": 195,
      "failed": 17
    },
    "byType": {
      "change": {
        "items": 212,
        "passed": 195,
        "failed": 17
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/git-checkout",
    "source": "nearest"
  }
}

Exit Code: 1
~~~

## all

~~~text
openspec validate --all --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "all",
    "returnedItems": 31,
    "totalItems": 220
  },
  "itemFindings": [
    {
      "id": "analysis-artifacts",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 2
    },
    {
      "id": "analysis-job-executor-dispatch",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "analysis-job-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "analysis-run-trace",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "capture-workflow",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[7].scenarios",
          "message": "Requirement \"双摄采集控制台\": scenario \"预览区根据轨道数自适应\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "cross-view-player-guidance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "frontend-capture-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "joint-view-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "live-coding-console",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "media-fragment-model",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0].scenarios",
          "message": "Requirement \"MediaFragment 持久化 + 双索引\": scenario \"Fragment 状态流转\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-analysis-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-analysis-result-composer",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[13]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[14]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-fused-player-overlay",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-global-player-roster",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-global-player-state",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-offline-refinement",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-online-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-player-association",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[8]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[15]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[16]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-player-trajectory-fusion",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-synchronized-analysis-clock",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-timing-authority",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-visual-acceptance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "next-tick-fast-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "performance-insights",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "player-display-diagnostics",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "recording-session-control",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "runtime-silent-failure-guardrails",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "stabilize-multiview-overlay-display",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[7]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "strengthen-multiview-cooperative-player-perception",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "video-overlay-hud",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "view-tracking-session",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    }
  ],
  "summary": {
    "totals": {
      "items": 220,
      "passed": 189,
      "failed": 31
    },
    "byType": {
      "change": {
        "items": 6,
        "passed": 6,
        "failed": 0
      },
      "spec": {
        "items": 214,
        "passed": 183,
        "failed": 31
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/git-checkout",
    "source": "nearest"
  }
}

Exit Code: 1
~~~

## restore

~~~text
openspec validate restore-confirmed-four-player-joint-analysis --strict
Change 'restore-confirmed-four-player-joint-analysis' is valid

Exit Code: 0
~~~

## document-audit

~~~text
python3 ../audit-docs.py
openspec/changes/preserve-recording-analysis-lineage/specs
analysis-job-orchestration Idempotent job submission missing scenarios []
analysis-task-management Analysis task list filters by recording session missing scenarios []
analysis-task-management 双摄录制派生任务归属一致性 missing scenarios []
library-item-workspace selected Job 必须通过素材归属校验 missing scenarios []
recording-analysis-bridge 分析任务归属录制 missing scenarios []
openspec/changes/restore-confirmed-four-player-joint-analysis/specs
multiview-fused-player-overlay 身份只读 canonical Player_N missing scenarios []
multiview-player-identity-stability team 语义与槽位语义单一事实源 missing scenarios []
structured-heatmap 系统暴露结构化热力图数据 missing scenarios []
Capability 7 Requirements {'ADDED': 19, 'MODIFIED': 5} Scenarios 116
Capability overlap with active restore []
tasks 35 checked 0 matrix cases 68 mapped tasks 35
Markdown link targets 0 JSON fenced samples 0
277c3c07d7ab9927f15fff0d9c08afbbb9cc808d563ada95016a72a464a761e0 40 openspec/changes/preserve-recording-analysis-lineage/.openspec.yaml
78b74aa619421d7bddce03f601e0eb7ff609a1bc36d8f3105876984ba8215f51 21694 openspec/changes/preserve-recording-analysis-lineage/acceptance-matrix.md
c58d62d938299b58113a45d523b9c205f8fe202ec7e539939b89570eef74b19c 39171 openspec/changes/preserve-recording-analysis-lineage/design.md
b575a6e9294bf11b3c017b8cf2d414b083a5ad014ac592b34cb6b52dd7b75b4c 9526 openspec/changes/preserve-recording-analysis-lineage/proposal.md
d52f8f65eb1e0cb3ca35528e2931c589d01e40a68774bc4c26fc2ba2b75ecd75 6005 openspec/changes/preserve-recording-analysis-lineage/specs/analysis-artifact-lineage/spec.md
fdd98bcbf81278eeff7e651e831567d5613819bac3d8634479215f005b47f6c2 12704 openspec/changes/preserve-recording-analysis-lineage/specs/analysis-job-orchestration/spec.md
54506c982a4b1c7cb6217f2fa1801660602579aebd505add4bba8b97ceaf9093 7719 openspec/changes/preserve-recording-analysis-lineage/specs/analysis-task-management/spec.md
2463aae64889060959ca8b46c8806c4258c1050c78089c6c4f7dc452160f5a69 1610 openspec/changes/preserve-recording-analysis-lineage/specs/frontend-analysis-mode-creation/spec.md
e805f1827cc6a8253713769a11d193bda2ef03c83e819fc5451fcc866195fb20 3289 openspec/changes/preserve-recording-analysis-lineage/specs/library-analysis-start/spec.md
a44f33b80e0e378d89e858298c62446f3c168389454ddd579484f3c2a8bcc3b3 4359 openspec/changes/preserve-recording-analysis-lineage/specs/library-item-workspace/spec.md
f181064297b7c99f142179b604efb74107c72ca5b9ea6bb95c25702ec44ec3ed 13338 openspec/changes/preserve-recording-analysis-lineage/specs/recording-analysis-bridge/spec.md
8207222af34c09689c415d8546fecfbb5e75ebc0cb697fdbda629fc59c81d4a9 10821 openspec/changes/preserve-recording-analysis-lineage/tasks.md

Exit Code: 0
~~~

## baseline-all

~~~text
openspec validate --all --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "all",
    "returnedItems": 31,
    "totalItems": 219
  },
  "itemFindings": [
    {
      "id": "analysis-artifacts",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 4
    },
    {
      "id": "analysis-job-executor-dispatch",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "analysis-job-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 3
    },
    {
      "id": "analysis-run-trace",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "capture-workflow",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[7].scenarios",
          "message": "Requirement \"双摄采集控制台\": scenario \"预览区根据轨道数自适应\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "cross-view-player-guidance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "frontend-capture-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "joint-view-runtime",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "live-coding-console",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[11]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "media-fragment-model",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0].scenarios",
          "message": "Requirement \"MediaFragment 持久化 + 双索引\": scenario \"Fragment 状态流转\" is missing a THEN step. A scenario needs a trigger and an outcome, e.g. \"- **WHEN** an invoice is voided\" and \"- **THEN** a credit note is issued\"."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-analysis-orchestration",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-analysis-result-composer",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[13]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[14]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-fused-player-overlay",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-global-player-roster",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-global-player-state",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-offline-refinement",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-online-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-player-association",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[8]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[15]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[16]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-player-trajectory-fusion",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[2]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-synchronized-analysis-clock",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[6]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "multiview-timing-authority",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "multiview-visual-acceptance",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "next-tick-fast-player-recovery",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "performance-insights",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "player-display-diagnostics",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[5]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "recording-session-control",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[1]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "runtime-silent-failure-guardrails",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[4]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "stabilize-multiview-overlay-display",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[0]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        },
        {
          "level": "WARNING",
          "path": "requirements[7]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "strengthen-multiview-cooperative-player-perception",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[3]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    },
    {
      "id": "video-overlay-hud",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[9]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 1
    },
    {
      "id": "view-tracking-session",
      "type": "spec",
      "valid": false,
      "issues": [
        {
          "level": "WARNING",
          "path": "requirements[10]",
          "message": "Requirement text is very long (>500 characters). Move examples and edge cases into scenarios, or split it into separate requirements that each state one behavior."
        }
      ],
      "durationMs": 0
    }
  ],
  "summary": {
    "totals": {
      "items": 219,
      "passed": 188,
      "failed": 31
    },
    "byType": {
      "change": {
        "items": 5,
        "passed": 5,
        "failed": 0
      },
      "spec": {
        "items": 214,
        "passed": 183,
        "failed": 31
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/main-baseline",
    "source": "nearest"
  }
}

Exit Code: 1
~~~

## baseline-archived

~~~text
openspec validate --archived --strict --json --report findings
{
  "report": {
    "kind": "validation-findings",
    "version": "1.0",
    "scope": "archived",
    "returnedItems": 17,
    "totalItems": 212
  },
  "itemFindings": [
    {
      "id": "2026-07-05-strengthen-automatic-calibration-diagnostics",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "2 incomplete tasks (10/12 completed)"
        }
      ],
      "durationMs": 2
    },
    {
      "id": "2026-07-08-add-dual-camera-sync-recording",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "40 incomplete tasks (0/40 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-07-09-improve-player-court-projection-reliability",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "15 incomplete tasks (35/50 completed)"
        }
      ],
      "durationMs": 2
    },
    {
      "id": "2026-07-13-fix-single-capture-live-timeline-and-stop-completion",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (33/34 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-07-17-refactor-navigation-and-capture-console",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "36 incomplete tasks (0/36 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-07-28-fix-orphan-recording-capture-take",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "3 incomplete tasks (18/21 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-07-31-player-identity-hard-lock",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (25/26 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-08-extract-reusable-view-tracking-session",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (25/26 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-08-10-showcase-mode-live-overlay",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "2 incomplete tasks (33/35 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-18-fix-joint-bootstrap-visual-gap",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "4 incomplete tasks (17/21 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-21-add-multiview-3d-ball-reconstruction",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (53/54 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-08-23-integrate-multiview-ball-analysis-display",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (39/40 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-23-multiview-progress-state-machine",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (20/21 completed)"
        }
      ],
      "durationMs": 1
    },
    {
      "id": "2026-08-24-fix-library-card-metadata-per-asset-independence",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "20 incomplete tasks (0/20 completed)"
        }
      ],
      "durationMs": 2
    },
    {
      "id": "2026-08-26-add-multiview-video-court-overlay",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (18/19 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-09-19-promote-match-state-segmentation-to-formal-analysis",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (31/32 completed)"
        }
      ],
      "durationMs": 0
    },
    {
      "id": "2026-09-27-condense-multiview-setup-steps",
      "type": "change",
      "valid": false,
      "issues": [
        {
          "level": "ERROR",
          "path": "tasks.md",
          "message": "1 incomplete task (21/22 completed)"
        }
      ],
      "durationMs": 1
    }
  ],
  "summary": {
    "totals": {
      "items": 212,
      "passed": 195,
      "failed": 17
    },
    "byType": {
      "change": {
        "items": 212,
        "passed": 195,
        "failed": 17
      }
    }
  },
  "root": {
    "path": "/private/tmp/p0-01-remediation.0SAqku/main-baseline",
    "source": "nearest"
  }
}

Exit Code: 1
~~~

## baseline-restore

~~~text
openspec validate restore-confirmed-four-player-joint-analysis --strict
Change 'restore-confirmed-four-player-joint-analysis' is valid

Exit Code: 0
~~~

## baseline-identity

~~~text
python3 ../audit-baseline.py
Baseline files with Git blob bytes verified 1849
baseline-all {'items': 219, 'passed': 188, 'failed': 31} all {'items': 220, 'passed': 189, 'failed': 31} identical finding details
baseline-archived {'items': 212, 'passed': 195, 'failed': 17} archived {'items': 212, 'passed': 195, 'failed': 17} identical finding details

Exit Code: 0
~~~

## audit-docs.py

~~~python
from pathlib import Path
from collections import Counter
import hashlib,json,re,subprocess
d=Path('openspec/changes/preserve-recording-analysis-lineage')
def reqs(p):
    op='base'
    rows={}
    for line in p.read_text().splitlines():
        m=re.match(r'^## (ADDED|MODIFIED|REMOVED|RENAMED) Requirements',line)
        if m: op=m[1]
        if line.startswith('### Requirement: '):
            name=line.removeprefix('### Requirement: ')
            rows[name]=(op,set())
        if line.startswith('#### Scenario: '):
            rows[name][1].add(line.removeprefix('#### Scenario: '))
    return rows
restore=Path('openspec/changes/restore-confirmed-four-player-joint-analysis/specs')
cnt=Counter()
scenarios=0
for folder in (d/'specs',restore):
    print(folder)
    for p in sorted(folder.glob('*/spec.md')):
        table=reqs(p)
        base=reqs(Path('openspec/specs')/p.parent.name/'spec.md') if (Path('openspec/specs')/p.parent.name/'spec.md').exists() else {}
        if folder==d/'specs':
            cnt.update(op for op,ss in table.values())
            scenarios+=sum(len(ss) for op,ss in table.values())
        for name,(op,ss) in table.items():
            if op=='MODIFIED':
                assert name in base, (p,name)
                missing=base[name][1]-ss
                print(p.parent.name,name,'missing scenarios',sorted(missing))
                if folder==d/'specs': assert not missing
print('Capability', len(list((d/'specs').glob('*/spec.md'))),'Requirements',dict(cnt),'Scenarios',scenarios)
print('Capability overlap with active restore', sorted({p.parent.name for p in (d/'specs').glob('*/spec.md')}&{p.parent.name for p in restore.glob('*/spec.md')}))
tasks=re.findall(r'^- \[([ xX])\]\s+(\d+\.\d+)',(d/'tasks.md').read_text(),re.M)
matrix=[line.split('|') for line in (d/'acceptance-matrix.md').read_text().splitlines() if re.match(r'^\| A-\d+',line)]
ids=[re.search(r'A-\d+',row[1])[0] for row in matrix]
assert ids==[f'A-{n:02}' for n in range(1,len(ids)+1)]
col=next(i for i,v in enumerate(next(line.split('|') for line in (d/'acceptance-matrix.md').read_text().splitlines() if line.startswith('| ID'))) if v.strip()=='任务')
referenced={j for row in matrix for j in re.findall(r'\d+\.\d+',row[col])}
task_ids={i for _,i in tasks}
assert len(tasks)==len(task_ids)
assert task_ids==referenced,(task_ids-referenced,referenced-task_ids)
assert not any(x.strip() for x,_ in tasks)
print('tasks',len(tasks),'checked',sum(x!=' ' for x,i in tasks),'matrix cases',len(matrix),'mapped tasks',len(referenced))
links=[]
json_examples=0
for p in sorted(d.rglob('*.md')):
    s=p.read_text()
    for target in re.findall(r'\]\(([^)]+)\)',s):
        links.append((p,target))
        if '://' not in target:
            path=target.split('#',1)[0]
            assert not path or (p.parent/path).exists(),(p,target)
    for block in re.findall(r'^\x60{3}json\s*\n(.*?)^\x60{3}\s*$',s,re.M|re.S):
        json.loads(block)
        json_examples+=1
print('Markdown link targets',len(links),'JSON fenced samples',json_examples)
for path in sorted(d.rglob('*')):
    if path.is_file():
        b=path.read_bytes()
        print(hashlib.sha256(b).hexdigest(),len(b),path.as_posix())
~~~

## audit-baseline.py

~~~python
from pathlib import Path
from collections import Counter
import hashlib,json,subprocess
raw=subprocess.check_output(['git','ls-tree','-rz','d1b74f0','--','openspec'])
n=0
for rec in raw.split(b'\0'):
    if not rec: continue
    meta,pname=rec.split(b'\t',1)
    mode,typ,sha=meta.split()
    p=Path('../main-baseline')/pname.decode('utf-8')
    v=p.read_bytes()
    assert hashlib.sha1(f'blob {len(v)}\0'.encode()+v).hexdigest().encode()==sha, p
    n+=1
print('Baseline files with Git blob bytes verified',n)
ev=Path('../evidence')
def read(label):
    s=(ev/(label+'.log')).read_text()
    return json.loads(s[s.index('{'):s.rindex('}')+1])
def findings(x):
    return { (r['id'],r['type']):sorted((i['level'],i['path'],i['message']) for i in r['issues']) for r in x['itemFindings']}
for a,b in [('baseline-all','all'),('baseline-archived','archived')]:
    l,r=read(a),read(b)
    assert findings(l)==findings(r)
    print(a,l['summary']['totals'],b,r['summary']['totals'],'identical finding details')
~~~

## 证据文件链接核验

~~~text
External source fetched through Notion connector https://app.notion.com/p/414f602574aa81a2bd37dd819f9833bf
External source fetched through Notion connector https://app.notion.com/p/41bf602574aa81ccaf75e4c28b8c8ca8
External source fetched through Notion connector https://app.notion.com/p/41cf602574aa8196b946cc2eecb0b5db
External source fetched through Notion connector https://app.notion.com/p/41ff602574aa8154bc11e1d961935b53
Resolved ../design.md
Resolved ../tasks.md
Resolved ../acceptance-matrix.md
Resolved validation-evidence.md
Resolved independent-review.md
Exit Code: 0
~~~
