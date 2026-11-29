"""python -m preprocess <명령>

  status                    등록된 원본 현황
  register SOURCE PDF       원본 PDF 등록 (SOURCE는 data/reference/corpus.json의 이름)
  statutes                  법령 파싱 + 한·영 대조 → data/processed/statutes/
  check-rates [--apply]     최저임금 고시와 rates.json 대조 (--apply: 일치하면 출처·verified 기록)
  guidebook                 금융 가이드북 → data/processed/guidebook/
  curated                   별표1·2 정리 문장을 원문과 대조 → data/processed/curated/
  chunks                    문서 → 청크, 새 release 생성 → data/processed/releases/<id>/
  promote [ID] [--force]    release를 CURRENT로 (ID 생략 시 가장 최근, 점검 실패면 거부)
  releases                  release 목록과 CURRENT
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from preprocess import curated, notices, raw_store, release, sources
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


def cmd_chunks(_: argparse.Namespace) -> int:
    m = release.build()
    c = m["counts"]
    print(f"release {m['release_id']}: 문서 {c['documents']}개 → 청크 {c['chunks']}개 "
          f"(나뉜 문서 {c['split_documents']}개, 길이 {c['length']})")
    print(f"corpus {c['by_corpus']}")
    failed = [k for k, v in m["checks"].items() if not v["ok"]]
    print("점검 통과" if not failed else f"점검 실패: {failed}")
    if m["changes"] is not None:
        print(f"CURRENT({m['compared_to']})와 차이 {m['changes']}")
    print(f"→ {release.RELEASES / m['release_id'] / 'report.md'}")
    if m["ok"]:
        print(f"확인 후: python -m preprocess promote {m['release_id']}")
    return 0 if m["ok"] else 1


def cmd_promote(args: argparse.Namespace) -> int:
    before = release.current_id()
    rid = release.promote(args.release_id, force=args.force)
    print(f"CURRENT: {before} → {rid}")
    return 0


def cmd_releases(_: argparse.Namespace) -> int:
    current = release.current_id()
    for rid in release.list_releases():
        m = json.loads((release.RELEASES / rid / "manifest.json").read_text(encoding="utf-8"))
        mark = "*" if rid == current else " "
        print(f"{mark} {rid}  청크 {m['counts']['chunks']:>4}  {'ok' if m['ok'] else '점검 실패'}")
    return 0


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
    sub.add_parser("chunks").set_defaults(func=cmd_chunks)
    s = sub.add_parser("promote")
    s.add_argument("release_id", nargs="?")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_promote)
    sub.add_parser("releases").set_defaults(func=cmd_releases)
    s = sub.add_parser("check-rates")
    s.add_argument("--apply", action="store_true")
    s.set_defaults(func=cmd_check_rates)
    args = p.parse_args(argv)
    return args.func(args)
