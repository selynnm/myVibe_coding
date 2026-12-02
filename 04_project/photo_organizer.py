import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import file_digest
from itertools import groupby
from pathlib import Path
import re
from shutil import copy2, which
from subprocess import DEVNULL, PIPE, TimeoutExpired, run
from uuid import uuid4

from blog_to_naver import MAX_PHOTOS, PERIOD_FOLDER, PHOTO_TYPES, VIDEO_TYPES


PREPARED_MEDIA = re.compile(r"[0-9]{8}_[0-9]{6}_([0-9a-f]{64})")
MEDIA_TYPES = PHOTO_TYPES | VIDEO_TYPES
KOREA_TIME = timezone(timedelta(hours=9))


def taken_at(path, image_module, *, allow_filename=True):
    try:
        with image_module.open(path) as image:
            # 34665는 EXIF 하위 영역, 36867은 원본 촬영 시각 항목입니다.
            exif = image.getexif()
            value = exif.get_ifd(34665).get(36867, exif.get(36867))
        if isinstance(value, str):
            return datetime.strptime(value.strip(), "%Y:%m:%d %H:%M:%S"), "촬영 기록"
    except (OSError, ValueError, SyntaxError, image_module.DecompressionBombError):
        pass

    match = re.match(r"^(\d{8})[_-](\d{6})(?!\d)", path.stem) if allow_filename else None
    if match:
        try:
            return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S"), "파일명"
        except ValueError:
            pass
    return None, "확인 불가"


def video_taken_at(path, probe):
    try:
        result = run(
            [probe, "-v", "error", "-protocol_whitelist", "file",
             "-show_entries", "format_tags=creation_time",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            stdout=PIPE, stderr=DEVNULL, timeout=15, text=True, encoding="utf-8",
        )
        if result.returncode == 0 and result.stdout.strip():
            stamp = datetime.fromisoformat(result.stdout.strip())
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(KOREA_TIME).replace(tzinfo=None)
            return stamp, "영상 촬영 기록"
    except (OSError, ValueError, TimeoutExpired):
        pass
    return None, "확인 불가"


def post_groups(photos):
    days = sorted({stamp.date() for stamp, _, _ in photos})
    gaps = [(right - left).days for left, right in zip(days, days[1:])]
    period = None
    if len(gaps) >= 2:
        for interval in (7, 14, 31):
            minimum = 28 if interval == 31 else interval - 1
            maximum = 31 if interval == 31 else interval + 1
            if all(minimum <= gap <= maximum for gap in gaps):
                period = interval
                break

    cutoff = {None: 8, 7: 6, 14: 13, 31: 28}[period]
    groups = []
    previous = None
    for photo in photos:
        day = photo[0].date()
        if not groups:
            groups.append([])
        elif day != previous:
            span = (day - groups[-1][0][0].date()).days
            gap = (day - previous).days
            if span >= 31 or gap >= cutoff:
                groups.append([])
        groups[-1].append(photo)
        previous = day
    return period, groups


def prepare_posts(output, media, unknown):
    existing = {
        match[1]
        for folder in output.iterdir() if folder.is_dir() and PERIOD_FOLDER.fullmatch(folder.name)
        for path in folder.iterdir() if path.is_file() and path.suffix.lower() in MEDIA_TYPES
        if (match := PREPARED_MEDIA.fullmatch(path.stem))
    } if output.is_dir() else set()
    remaining = []
    over_limit = []
    for day, items in groupby(sorted(media), key=lambda item: item[0].date()):
        daily = list(items)
        photo_count = sum(path.suffix.lower() in PHOTO_TYPES for _, _, path in daily)
        if photo_count > MAX_PHOTOS:
            over_limit.append((day, photo_count, len(daily) - photo_count))
        else:
            remaining.extend(item for item in daily if item[1] not in existing)
    period, groups = post_groups(remaining)
    if groups:
        print("분류 기준:", {7: "주간", 14: "격주", 31: "월간", None: "최대 31일 / 촬영일 간격 8일 기준"}[period])
    else:
        print("새로 분류할 사진이나 영상이 없습니다.")
    for group in groups:
        batches = [[]]
        batch_photos = 0
        for _, items in groupby(group, key=lambda item: item[0].date()):
            daily = list(items)
            daily_photos = sum(path.suffix.lower() in PHOTO_TYPES for _, _, path in daily)
            if batch_photos + daily_photos > MAX_PHOTOS:
                batches.append([])
                batch_photos = 0
            batches[-1].extend(daily)
            batch_photos += daily_photos
        for batch in batches:
            first, last = batch[0][0], batch[-1][0]
            end = f"{last:%m%d}" if first.year == last.year else f"{last:%Y%m%d}"
            base = f"{first:%Y%m%d}~{end}"
            copies = {
                f"{stamp:%Y%m%d_%H%M%S}_{digest}{source.suffix.lower()}": source
                for stamp, digest, source in batch
            }
            for number in range(1, 10000):
                target = output / (base if number == 1 else f"{base}-{number:02d}")
                if target.is_dir() and (target / "메모.txt").is_file() and {
                    path.name for path in target.iterdir() if path.is_file() and path.suffix.lower() in MEDIA_TYPES
                } == copies.keys():
                    break
                if not target.exists():
                    output.mkdir(parents=True, exist_ok=True)
                    staging = output / f".준비-{uuid4().hex}"
                    staging.mkdir()
                    try:
                        for name, source in copies.items():
                            copy2(source, staging / name)
                        days = sorted({stamp.date() for stamp, _, _ in batch})
                        (staging / "메모.txt").write_text(
                            "# 각 항목 아래의 빈 줄에 입력하세요.\n[이 기간에 한 일]\n\n"
                            + "\n".join(f"[{day:%Y-%m-%d}]\n" for day in days),
                            encoding="utf-8",
                        )
                        staging.rename(target)
                    except FileExistsError:
                        continue
                    finally:
                        if staging.is_dir():
                            for path in staging.iterdir():
                                path.unlink()
                            staging.rmdir()
                    break
            else:
                raise ValueError(f"분류 폴더 이름을 정하지 못했습니다. {base}")
            photo_count = sum(path.suffix.lower() in PHOTO_TYPES for _, _, path in batch)
            print(f"{target.name}  사진 {photo_count}장, 영상 {len(batch) - photo_count}개")
    print("\n[자동 분류 제외]")
    unknown_photos = sum(Path(name).suffix.lower() in PHOTO_TYPES for name in unknown)
    print(f"촬영일 미확인 · 사진 {unknown_photos}장, 영상 {len(unknown) - unknown_photos}개")
    print(f"사진 {MAX_PHOTOS}장 한도 초과 · {len(over_limit)}일")
    for day, photos, videos in over_limit:
        print(f"  {day} · 사진 {photos}장, 영상 {videos}개")


def main():
    parser = argparse.ArgumentParser(description="촬영 날짜·시간별로 소재를 분류하고 같은 파일을 찾습니다.")
    parser.add_argument("folder", type=Path, help="소재를 찾을 폴더. 하위 폴더도 포함합니다.")
    parser.add_argument("--prepare", type=Path, metavar="결과폴더", help="개인 기록형 게시글 폴더와 메모 양식을 만듭니다.")
    args = parser.parse_args()
    if not args.folder.is_dir():
        parser.exit(1, "사진 폴더를 찾을 수 없습니다.\n")

    try:
        from PIL import Image
    except ModuleNotFoundError as error:
        if error.name != "PIL":
            raise
        parser.exit(1, "촬영 기록을 읽으려면 프로젝트 환경에 Pillow가 필요합니다.\n")

    root = args.folder.resolve()
    output = args.prepare.resolve() if args.prepare else None
    if output and (output == root or root.is_relative_to(output)):
        parser.exit(1, "결과 폴더는 원본 폴더와 같거나 원본 폴더의 상위일 수 없습니다.\n")
    candidates = []
    dated = []
    unknown = []
    fingerprints = defaultdict(list)
    errors = []
    probe = which("ffprobe") if output else None
    probe_warning = False
    paths = sorted(root.rglob("*"), key=lambda path: (path.as_posix().casefold(), path.as_posix()))
    for path in paths:
        if output and path.is_relative_to(output):
            continue
        if not path.is_file() or path.suffix.lower() not in (MEDIA_TYPES if output else PHOTO_TYPES):
            continue
        name = path.relative_to(root).as_posix()
        try:
            with path.open("rb") as photo:
                digest = file_digest(photo, "sha256").hexdigest()
                fingerprints[digest].append(name)
        except OSError:
            errors.append(name)
            continue
        if path.suffix.lower() in VIDEO_TYPES:
            if probe:
                stamp, source = video_taken_at(path, probe)
            else:
                probe_warning = True
                stamp, source = None, "확인 불가"
        else:
            stamp, source = taken_at(path, Image, allow_filename=output is None)
        if stamp is None:
            unknown.append(name)
        else:
            dated.append((stamp, name, source))
            if output and len(fingerprints[digest]) == 1:
                candidates.append((stamp, digest, path))

    if output:
        print(f"소재 {len(dated) + len(unknown)}개 / 촬영 시각 확인 불가 {len(unknown)}개")
    else:
        print(f"사진 {len(dated) + len(unknown)}장 / 촬영 시각 확인 불가 {len(unknown)}장")
    if probe_warning:
        print("ffprobe를 찾지 못해 영상의 촬영 시각을 확인하지 못했습니다.")
    for day, photos in groupby(sorted(dated), key=lambda photo: photo[0].date()):
        print(f"\n[{day}]")
        for hour, group in groupby(photos, key=lambda photo: photo[0].hour):
            print(f"  {hour:02d}시")
            for stamp, name, source in group:
                print(f"    {stamp:%H:%M:%S}  {name} ({source})")
    if unknown:
        print("\n[촬영 시각 확인 불가]")
        for name in unknown:
            print(f"  {name}")

    duplicates = [names for names in fingerprints.values() if len(names) > 1]
    print(f"\n[내용이 같은 파일 {len(duplicates)}그룹]")
    for index, names in enumerate(duplicates, 1):
        print(f"  그룹 {index}")
        for name in names:
            print(f"    {name}")
    if errors:
        print(f"\n[읽기 실패 {len(errors)}장]")
        for name in errors:
            print(f"  {name}")
        return 1
    if output:
        try:
            prepare_posts(output, candidates, unknown)
        except (OSError, ValueError) as error:
            parser.exit(1, f"게시글 폴더를 준비하지 못했습니다. {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
