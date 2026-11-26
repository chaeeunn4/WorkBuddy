"""python -m preprocess <명령>

  status                    등록된 원본 현황
  register SOURCE PDF       원본 PDF 등록 (SOURCE는 data/reference/corpus.json의 이름)
  statutes                  법령 파싱 + 한·영 대조 → data/processed/statutes/
  check-rates [--apply]     최저임금 고시와 rates.json 대조 (--apply: 일치하면 출처·verified 기록)
  guidebook                 금융 가이드북 → data/processed/guidebook/
  curated                   별표1·2 정리 문장을 원문과 대조 → data/processed/curated/
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from preprocess import curated, notices, raw_store, sources
from preprocess.guidebook import build as guidebook_build
from preprocess.statutes import build


def cmd_status(_: argparse.Namespace) -> int:
    for sid, cfg in sources.load().items():
        snaps = raw_store.list_snapshots(sid)
        latest = snaps[-1] if snaps else None
        mark = f"{latest.snapshot_id}  {latest.manifest['original_name']}" if latest else "미등록"
        print(f"{sid:<22} {cfg['kind']:<12} {cfg['role']:<10} {mark}")
    return 0


def cmd_register(args: argparse.Namespace) -> int:
    sources.get(args.source)
    snap, created = raw_store.register(args.source, Path(args.pdf))
    print(("등록: " if created else "이미 등록된 파일: ") + str(snap.path))
    return 0


def cmd_statutes(_: argparse.Namespace) -> int:
    report = build.build()
    for sid, s in report["sources"].items():
        status = s.get("status") or {"pending": s.get("pending", 0)}
        print(f"{sid:<22} 시행 {s.get('enforcement_date')}  조문 {s['articles']:>4}  {status}"
              + (f"  경고 {len(s['warnings'])}" if s.get("warnings") else ""))
    if report["not_registered"]:
        print("미등록:", ", ".join(report["not_registered"]))
    print(f"확인할 조문 {len(report['review'])}개 → {build.OUT_DIR / 'report.md'}")
    return 0


def cmd_check_rates(args: argparse.Namespace) -> int:
    ok = True
    for r in notices.check(apply=args.apply):
        print(f"{r['source']}: {r.get('notice_no', '')} {r.get('hourly', '')}원 "
              f"{r.get('start', '')}~{r.get('end', '')} → {r['result']}")
        ok &= r["result"] == "일치"
    if args.apply:
        print("일치한 항목의 출처와 verified를 rates.json에 기록했습니다.")
    return 0 if ok else 1


def cmd_guidebook(_: argparse.Namespace) -> int:
    report = guidebook_build.build()
    excluded = {k: len(v) for k, v in report["pages_excluded"].items()}
    print(f"문서 {report['documents']}개 {report['by_kind']}")
    print(f"제외한 쪽 {excluded}")
    print(f"경고 {len(report['warnings'])}건, 한국어 짝이 짧은 문서 {len(report['ko_ratio_low'])}개, "
          f"하이픈 잔여 {report['hyphen_residue']}건")
    refs = {k: (len(v["entities"]) if v["included"] else "제외") for k, v in report["references"].items()}
    linked = sum(1 for v in report["links"].values() if v)
    print(f"부록 문서 {refs}, 부록을 가리키는 본문 {linked}개")
    print(f"그림 있는 쪽 {report['figure_pages']}개, 직접 확인할 쪽 {report['image_heavy_pages']}")
    print(f"→ {guidebook_build.OUT_DIR / 'report.md'}")
    return 0


def cmd_curated(_: argparse.Namespace) -> int:
    report = curated.build()
    for sid, a in report["annexes"].items():
        state = "미등록" if not a["registered"] else ("일치" if a["revised_ok"] else "불일치")
        print(f"{sid}: 개정일 {a['revised_found']} → {state}")
    print(f"문서 {report['documents']}개, 대조 실패 {len(report['failed'])}개 {report['failed'] or ''}")
    if not report["reviewed_by"]:
        print("검토 전: 문장을 확인한 뒤 curated_notes.json의 reviewed_by·reviewed_at을 채우세요 "
              "(그 전까지 status=unreviewed, 검색에서 제외).")
    print(f"→ {curated.OUT_DIR / 'report.md'}")
    return 1 if report["failed"] else 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m preprocess", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status").set_defaults(func=cmd_status)
    s = sub.add_parser("register")
    s.add_argument("source")
    s.add_argument("pdf")
    s.set_defaults(func=cmd_register)
    sub.add_parser("statutes").set_defaults(func=cmd_statutes)
    sub.add_parser("guidebook").set_defaults(func=cmd_guidebook)
    sub.add_parser("curated").set_defaults(func=cmd_curated)
    s = sub.add_parser("check-rates")
    s.add_argument("--apply", action="store_true")
    s.set_defaults(func=cmd_check_rates)
    args = p.parse_args(argv)
    return args.func(args)
