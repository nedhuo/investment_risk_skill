from __future__ import annotations

import json

from .skill_engine import SkillEngine, build_arg_parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()
    SkillEngine.check_python_version()
    engine = SkillEngine(config_path=args.config)
    errors = engine.validate_config()
    if errors:
        print("Config validation failed:")
        for item in errors:
            print(f"- {item}")
        return 2
    result = engine.run(mode=args.mode)
    print(
        json.dumps(
            {
                "success": result.success,
                "mode": result.mode,
                "started_at": result.started_at.isoformat(),
                "ended_at": result.ended_at.isoformat(),
                "report_path": result.report_path,
                "error_stage": result.error_stage,
                "message": result.message,
            },
            ensure_ascii=False,
        )
    )
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())

