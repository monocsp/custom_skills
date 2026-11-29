// Figma Snapshot Sync — role map 기반 Figma 실측값 스냅샷 + Dart 상수 생성기.
// (기존 사내 figma_extractor 도구에서 이식)
//
// 경로는 bin/project_paths.dart 가 프로젝트 `.dlp/config.json` 으로 푼다(아래 괄호는 기본값).
//
// 입력:
//   <figma_config_dir>/figma-snapshot-{slug}.json   (role map — 기본 이 도구의 tool/config, --config-dir 로 바꾼다)
//   FIGMA_TOKEN, FIGMA_FILE_KEY  (.env 파일 또는 환경변수)
//
// 출력:
//   <figma_snapshot_dir>/{slug}.json                        (SSOT, git-tracked — 기본 docs/figma-snapshots)
//   <layout.design_system_root>/generated/{slug}_tokens.dart (Dart 상수 — 기본 lib/design_system)
//
// 사용법:
//   cd <figma-sync 스킬>/tool
//   DLP_ROOT=<프로젝트> dart run bin/figma_sync.dart --slug example
//   DLP_ROOT=<프로젝트> dart run bin/figma_sync.dart --slug example --dry-run   # snapshot diff만 출력
//   (--root <프로젝트> 로 줘도 된다. 둘 다 없으면 cwd 위로 .dlp/config.json 이나 Flutter 앱을 찾는다)
//
// 설계 원칙:
//   1. Figma 가 SSOT — snapshot 은 기계 SSOT, 위젯 코드는 generated 상수 참조
//   2. `git diff <figma_snapshot_dir>/{slug}.json` 로 Figma 변경사항 리뷰
//   3. fetchedAt 타임스탬프 + fileKey 로 재현성 보장
//   4. **fail-closed (INV-1, INV-2)** — root/element 한 개라도 미해석이면
//      snapshot 미작성 + exit 2. 빈 `screens` config 도 거부.
//      2026-05-15 테마 진행 화면 캐스케이드의 직접 원인이었음.
//   5. 견본 칠과 옆 표 글자가 어긋난 칸은 config `labelFills` 로 **선언한 칸만** 표 글자를
//      따른다(2026-09-30 — `_readLabelFills` 머리말). snapshot 에는 견본 원값을 그대로 두고
//      그 옆에 `labelFill` 을 적는다. 생성 파일·snapshot 을 손으로 고치면 drift 테스트가 막는다.
//
// Exit codes:
//   0  성공
//   2  unresolved Figma node (INV-1 위반) — snapshot 미작성
//   64 usage · 프로젝트 루트를 못 찾음
//   65 .env 누락
//   66 Figma API HTTP error
//   67 config 결함 (빈 screens, screen 에 elements 없음 등)
//   70 generated dart format 실패 (해시 기준 확보 불가 — 생성 실패 취급)

import 'dart:convert';
import 'dart:io';

import 'project_paths.dart';

const _baseUrl = 'https://api.figma.com/v1';

Future<void> main(List<String> args) async {
  final slug = _arg(args, '--slug');
  if (slug == null) {
    stderr.writeln(
      'usage: dart run bin/figma_sync.dart --slug <slug> [--dry-run] '
      '[--regen-dart-only] [--root <프로젝트>] [--config-dir <dir>]',
    );
    exit(64);
  }
  final dryRun = args.contains('--dry-run');
  final regenDartOnly = args.contains('--regen-dart-only');

  final paths = ProjectPaths.resolve(args);
  if (regenDartOnly) {
    final snapshotPath = '${paths.snapshotDir}/$slug.json';
    final snapshot =
        jsonDecode(File(snapshotPath).readAsStringSync())
            as Map<String, dynamic>;
    final dartPath =
        '${paths.designSystemRoot}/generated/${slug.replaceAll('-', '_')}_tokens.dart';
    File(dartPath).writeAsStringSync(_generateDart(slug, snapshot, paths));
    _writeIntegrity(paths, slug, dartPath);
    stderr.writeln('✅ regen dart only → $dartPath');
    exit(0);
  }

  final env = loadDotEnv();
  final token = envValue(env, 'FIGMA_TOKEN');
  final fileKey = envValue(env, 'FIGMA_FILE_KEY');
  if (token == null || fileKey == null) {
    stderr.writeln('FIGMA_TOKEN / FIGMA_FILE_KEY 필요 (.env 또는 환경변수)');
    exit(65);
  }

  final configPath = '${paths.configDir}/figma-snapshot-$slug.json';
  final configFile = File(configPath);
  if (!configFile.existsSync()) {
    stderr.writeln('❌ config 누락: $configPath');
    stderr.writeln(
      '   role map 은 프로젝트 데이터다 — figma_config_dir(.dlp/config.json) 이나 --config-dir 로 '
      '그 폴더를 가리키게 한다. 형식: tool/config/README.md · 예시 figma-snapshot-example.json',
    );
    exit(67);
  }
  final config =
      jsonDecode(configFile.readAsStringSync()) as Map<String, dynamic>;
  final screensRaw = config['screens'];
  if (screensRaw is! Map || screensRaw.isEmpty) {
    stderr.writeln(
      '❌ config $configPath: `screens` 가 비어 있거나 Map 이 아님 — '
      'INV-2 위반 (빈 screens snapshot 금지)',
    );
    exit(67);
  }
  final screens = screensRaw.cast<String, dynamic>();
  for (final entry in screens.entries) {
    final cfg = entry.value;
    if (cfg is! Map ||
        cfg['rootNodeId'] is! String ||
        (cfg['rootNodeId'] as String).isEmpty) {
      stderr.writeln('❌ config screen ${entry.key}: rootNodeId 누락/빈 문자열');
      exit(67);
    }
    final elements = cfg['elements'];
    if (elements is! Map || elements.isEmpty) {
      stderr.writeln(
        '❌ config screen ${entry.key}: elements 비어 있음 — '
        'role map 에 최소 1개 노드 정의 필요',
      );
      exit(67);
    }
  }
  final labelFills = _readLabelFills(config, screens, configPath);

  // 1. 모든 nodeId 수집
  final allIds = <String>{};
  for (final screen in screens.values) {
    allIds.add(screen['rootNodeId'] as String);
    final elements = (screen['elements'] as Map).cast<String, String>();
    allIds.addAll(elements.values);
  }
  for (final decl in labelFills.values) {
    allIds.add(decl.labelNodeId);
  }
  stderr.writeln('→ ${allIds.length}개 노드 fetch 중... ($fileKey)');

  // 2. 단일 요청으로 일괄 fetch (Figma API 는 ids 쉼표 구분 지원)
  final uri = Uri.parse(
    '$_baseUrl/files/$fileKey/nodes?ids=${allIds.join(',')}',
  );
  final req = await HttpClient().getUrl(uri);
  req.headers.set('X-Figma-Token', token);
  final res = await req.close();
  if (res.statusCode != 200) {
    stderr.writeln(
      'Figma API ${res.statusCode}: ${await res.transform(utf8.decoder).join()}',
    );
    exit(66);
  }
  final data =
      jsonDecode(await res.transform(utf8.decoder).join())
          as Map<String, dynamic>;
  final nodes = (data['nodes'] as Map).cast<String, dynamic>();

  // 3. Snapshot 조립 — fail-closed: 미해석 노드 1개라도 있으면 snapshot 미작성
  final now = DateTime.now().toUtc().toIso8601String();
  final snapshot = {
    'slug': slug,
    'fetchedAt': now,
    'figmaFile': fileKey,
    // v2: fillArgb/gradient/shadows/layoutGrids/textColorArgb 추가 (additive).
    // v3: blurs 추가 (additive).
    // v4: labelFill 추가 (additive — config labelFills 로 선언한 칸에만 붙는다).
    'schemaVersion': 4,
    'screens': <String, dynamic>{},
  };
  final unresolved = <String>[];
  for (final entry in screens.entries) {
    final screenKey = entry.key;
    final screenCfg = entry.value as Map<String, dynamic>;
    final rootId = screenCfg['rootNodeId'] as String;
    final elements = (screenCfg['elements'] as Map).cast<String, String>();

    final rootNode = nodes[rootId]?['document'] as Map<String, dynamic>?;
    if (rootNode == null) {
      unresolved.add('$screenKey.<root> ($rootId)');
      continue;
    }

    final elementsOut = <String, dynamic>{};
    for (final elemEntry in elements.entries) {
      final node = nodes[elemEntry.value]?['document'] as Map<String, dynamic>?;
      if (node == null) {
        unresolved.add('$screenKey.${elemEntry.key} (${elemEntry.value})');
        continue;
      }
      elementsOut[elemEntry.key] = _extractNode(node);
    }

    (snapshot['screens'] as Map)[screenKey] = {
      'rootNodeId': rootId,
      'root': _extractNode(rootNode, includeChildren: false),
      'elements': elementsOut,
    };
  }
  for (final e in labelFills.entries) {
    if (nodes[e.value.labelNodeId]?['document'] == null) {
      unresolved.add('labelFills.${e.key} (${e.value.labelNodeId})');
    }
  }

  if (unresolved.isNotEmpty) {
    stderr.writeln('❌ Figma source 불해석 ${unresolved.length}개 — INV-1 위반');
    stderr.writeln(
      '   file_key=$fileKey 에서 해당 node 가 사라졌거나, '
      'config 의 node id 가 다른 파일 소유일 수 있음.',
    );
    stderr.writeln('   확인: https://www.figma.com/file/$fileKey');
    for (final id in unresolved) {
      stderr.writeln('   - $id');
    }
    stderr.writeln('→ snapshot 미작성 (fail-closed). 해결 후 재실행.');
    exit(2);
  }

  // 3-b. labelFills — 선언한 칸 옆에 표 글자 값을 적는다(견본 원값 fillHex/fillArgb 는 그대로).
  final snapshotScreens = snapshot['screens'] as Map<String, dynamic>;
  for (final e in labelFills.entries) {
    final dot = e.key.indexOf('.');
    final screen = snapshotScreens[e.key.substring(0, dot)] as Map;
    final target =
        (screen['elements'] as Map)[e.key.substring(dot + 1)]
            as Map<String, dynamic>;
    final labelNode =
        nodes[e.value.labelNodeId]['document'] as Map<String, dynamic>;
    target['labelFill'] = _resolveLabelFill(
      e.key,
      e.value,
      labelNode,
      snapshotScreens,
      target,
    );
  }

  // 4. Snapshot 쓰기
  final snapshotPath = '${paths.snapshotDir}/$slug.json';
  final snapshotJson = const JsonEncoder.withIndent('  ').convert(snapshot);
  if (dryRun) {
    stderr.writeln('--- DRY RUN: snapshot preview ---');
    stdout.writeln(snapshotJson);
    exit(0);
  }
  Directory(snapshotPath).parent.createSync(recursive: true);
  File(snapshotPath).writeAsStringSync('$snapshotJson\n');
  stderr.writeln('✅ $snapshotPath');

  // 5. Dart 상수 생성 (+ 무결성 사이드카 — 수기 수정/재생성 누락 감지용)
  final dartPath =
      '${paths.designSystemRoot}/generated/${slug.replaceAll('-', '_')}_tokens.dart';
  Directory(
    dartPath.substring(0, dartPath.lastIndexOf('/')),
  ).createSync(recursive: true);
  File(dartPath).writeAsStringSync(_generateDart(slug, snapshot, paths));
  _writeIntegrity(paths, slug, dartPath);
  stderr.writeln('✅ $dartPath');
}

/// generated dart 를 `dart format` 으로 정규화한 뒤 무결성 사이드카를 기록한다.
/// 게이트의 `dart format .` 이 generated 도 건드리므로 포맷 후 본문이 해시
/// 기준이어야 안정적이다. 사이드카 형식(2줄):
///   1줄 = generated dart 본문 FNV-1a64  → 수기 수정·재생성 누락 감지
///   2줄 = snapshot json 본문 FNV-1a64   → snapshot 수기 변조(fetchedAt 유지) 감지
/// drift 테스트가 양쪽을 재계산·대조한다 (codex 평가 M3 + 재평가 보강).
void _writeIntegrity(ProjectPaths paths, String slug, String dartPath) {
  final fmt = Process.runSync(Platform.resolvedExecutable, [
    'format',
    dartPath,
  ]);
  if (fmt.exitCode != 0) {
    // 포맷 실패 본문을 해시하면 게이트와 영원히 어긋난다 — 생성 실패로 처리.
    stderr.writeln('❌ dart format 실패(${fmt.exitCode}): ${fmt.stderr}');
    exit(70);
  }
  final formatted = File(dartPath).readAsStringSync();
  final snapshotJson = File(
    '${paths.snapshotDir}/$slug.json',
  ).readAsStringSync();
  final path = '${paths.snapshotDir}/$slug.tokens.fnv1a';
  File(path).writeAsStringSync(
    '${_fnv1a64(utf8.encode(formatted))}\n'
    '${_fnv1a64(utf8.encode(snapshotJson))}\n',
  );
  stderr.writeln('✅ $path');
}

/// FNV-1a 64-bit (Dart int 는 64-bit wrap-around — JS 컴파일 미사용 CLI 전용).
/// 음수 int 의 toRadixString 은 '-' 를 붙이므로 32-bit 반쪽으로 나눠 렌더링.
String _fnv1a64(List<int> bytes) {
  var hash = 0xcbf29ce484222325;
  for (final b in bytes) {
    hash ^= b;
    hash *= 0x100000001b3;
  }
  final hi = hash >>> 32;
  final lo = hash & 0xFFFFFFFF;
  return hi.toRadixString(16).padLeft(8, '0') +
      lo.toRadixString(16).padLeft(8, '0');
}

String? _arg(List<String> args, String name) {
  final i = args.indexOf(name);
  if (i < 0 || i + 1 >= args.length) return null;
  return args[i + 1];
}

// 루트 탐색·.env 읽기는 project_paths.dart(세 도구 공용).

typedef _LabelFillDecl = ({String labelNodeId, String reason});

/// config `labelFills` — 견본 칠 대신 옆 **표 글자**(«Neutral0, 18%»)를 따르는 칸.
///
/// 왜 있나(2026-09-30): Figma 색 표의 stroke-2 다크 칸은 글자가 «Neutral0, 18%» 인데 견본은
///   stroke-2 변수에 연결된 #F9F9F8 18% 다. 디자이너가 가독성 때문에 그렇게 뒀다고 해서 Figma 는
///   그대로 두고, 앱은 표 글자를 따르기로 했다(사용자 결정). 이 도구는 견본 칠만 읽으므로 그런 칸을
///   **선언으로만** 돌린다. 생성 파일이나 snapshot 을 손으로 고치면 drift 테스트가 막는다.
///
/// 형식: `{"<screen>.<element>": {"labelNodeId": "1:2", "reason": "…"}}`
/// fail-closed(exit 67): Map 이 아님 · config 에 없는 칸 · 글자 노드 id 누락 · 사유가 없거나 여러 줄.
Map<String, _LabelFillDecl> _readLabelFills(
  Map<String, dynamic> config,
  Map<String, dynamic> screens,
  String configPath,
) {
  final raw = config['labelFills'];
  if (raw == null) return const {};
  if (raw is! Map) {
    stderr.writeln('❌ config $configPath: labelFills 는 Map 이어야 한다');
    exit(67);
  }
  final out = <String, _LabelFillDecl>{};
  for (final entry in raw.entries) {
    final key = '${entry.key}';
    final dot = key.indexOf('.');
    final screen = dot > 0 ? screens[key.substring(0, dot)] : null;
    final elements = screen is Map ? screen['elements'] : null;
    if (elements is! Map || !elements.containsKey(key.substring(dot + 1))) {
      stderr.writeln(
        '❌ config labelFills.$key: «<screen>.<element>» 형식으로 이 config 에 있는 칸을 가리켜야 한다',
      );
      exit(67);
    }
    final v = entry.value;
    final labelNodeId = v is Map ? v['labelNodeId'] : null;
    final reason = v is Map ? v['reason'] : null;
    if (labelNodeId is! String || labelNodeId.isEmpty) {
      stderr.writeln('❌ config labelFills.$key: labelNodeId(표 글자 노드) 누락');
      exit(67);
    }
    if (reason is! String ||
        reason.trim().length < 10 ||
        reason.contains('\n')) {
      stderr.writeln(
        '❌ config labelFills.$key: reason 은 한 줄 10자 이상 — 왜 견본이 아니라 글자를 따르나',
      );
      exit(67);
    }
    out[key] = (labelNodeId: labelNodeId, reason: reason.trim());
  }
  return out;
}

/// 표 글자 «Neutral0, 18%» → 같은 slug 의 원색 칸(`neutral0`) 칠 + 18% 알파.
///
/// 글자 문법은 표에 실제로 쓰인 세 꼴뿐이다 — «<원색이름><단계>» · «<원색이름><단계>, <퍼센트>%» ·
/// «#RRGGBB». 원색은 이 snapshot 의 칸 이름으로 찾는다. 없거나 둘 이상이면 멈춘다. 원색이 반투명이면
/// 글자의 퍼센트와 합치는 규칙이 정해져 있지 않아 역시 멈춘다(exit 67).
/// «#RRGGBB» 는 원색 표(Primitive) 자신의 글자다 — 가리킬 원색이 없으니 그 값을 불투명 색으로 쓴다
///   (2026-11-18 Neutral900: 글자는 «#1A1816» 으로 고쳐졌는데 견본 사각형은 변수 없는 맨 칠
///   #25201E 로 남았다. 사용자 결정 Q5 a — 글자를 따라 먼저 반영하고 견본이 고쳐지면 선언을 지운다).
Map<String, String> _resolveLabelFill(
  String key,
  _LabelFillDecl decl,
  Map<String, dynamic> labelNode,
  Map<String, dynamic> snapshotScreens,
  Map<String, dynamic> target,
) {
  Never fail(String why) {
    stderr.writeln('❌ labelFills.$key (글자 노드 ${decl.labelNodeId}): $why');
    exit(67);
  }

  if (labelNode['type'] != 'TEXT') {
    fail('글자(TEXT) 노드가 아니다 — ${labelNode['type']}');
  }
  final label = ((labelNode['characters'] as String?) ?? '').trim();
  final sampleArgb = target['fillArgb'];
  if (sampleArgb is! String) fail('대상 칸에 단색 견본 칠이 없다');
  void report(String fillArgb) => stderr.writeln(
    fillArgb == sampleArgb
        ? '↺ $key: 표 글자 «$label» 와 견본 칠이 같아졌다(0x$fillArgb) — '
              'config labelFills 에서 이 칸을 지워도 된다'
        : '↺ $key: 표 글자 «$label» → 0x$fillArgb (견본 칠 0x$sampleArgb 대신)',
  );

  final hex = RegExp(r'^#([0-9A-Fa-f]{6})$').firstMatch(label);
  if (hex != null) {
    final rgb = (hex.group(1) ?? '').toUpperCase();
    final fillArgb = 'FF$rgb';
    report(fillArgb);
    return {
      'labelNodeId': decl.labelNodeId,
      'label': label,
      'fillHex': '#$rgb',
      'fillArgb': fillArgb,
      'reason': decl.reason,
    };
  }

  final m = RegExp(
    r'^([A-Za-z]+)\s*(\d+)(?:\s*,\s*(\d{1,3})\s*%)?$',
  ).firstMatch(label);
  if (m == null) {
    fail('표 글자 «$label» 를 «원색이름+단계[, 퍼센트%]» 나 «#RRGGBB» 로 읽지 못한다');
  }
  final primitiveKey = '${(m.group(1) ?? '').toLowerCase()}${m.group(2)}';
  final hits = <String>[];
  Map? primitive;
  for (final s in snapshotScreens.entries) {
    final elements = (s.value as Map)['elements'] as Map;
    if (elements.containsKey(primitiveKey)) {
      hits.add('${s.key}.$primitiveKey');
      primitive = elements[primitiveKey] as Map;
    }
  }
  if (primitive == null || hits.length != 1) {
    fail('원색 칸 «$primitiveKey» 가 이 slug 에 ${hits.length}개다 — 정확히 하나여야 한다');
  }
  final primitiveArgb = primitive['fillArgb'];
  final primitiveHex = primitive['fillHex'];
  if (primitiveArgb is! String ||
      primitiveHex is! String ||
      !primitiveArgb.startsWith('FF')) {
    fail('원색 ${hits.single} 이 불투명 단색이 아니다($primitiveArgb)');
  }
  final pct = int.parse(m.group(3) ?? '100');
  if (pct > 100) fail('퍼센트가 100 을 넘는다 — $pct%');
  final alpha = (pct / 100 * 255)
      .round()
      .toRadixString(16)
      .padLeft(2, '0')
      .toUpperCase();
  final fillArgb = '$alpha${primitiveArgb.substring(2)}';
  report(fillArgb);
  return {
    'labelNodeId': decl.labelNodeId,
    'label': label,
    'primitive': hits.single,
    'fillHex': primitiveHex,
    'fillArgb': fillArgb,
    'reason': decl.reason,
  };
}

Map<String, dynamic> _extractNode(
  Map<String, dynamic> n, {
  bool includeChildren = false,
}) {
  final out = <String, dynamic>{
    'nodeId': n['id'],
    'name': n['name'],
    'type': n['type'],
  };
  final bb = n['absoluteBoundingBox'] as Map?;
  if (bb != null) out['bbox'] = {'w': bb['width'], 'h': bb['height']};

  if (n.containsKey('cornerRadius')) {
    out['cornerRadius'] = (n['cornerRadius'] as num).toDouble();
  }
  // 비-TEXT 노드의 stroke 추출 (border) — fake-bold 와 분리. visible:false 스킵.
  if (n['type'] != 'TEXT') {
    final strokes = (n['strokes'] as List?)
        ?.cast<Map<String, dynamic>>()
        .where((s) => s['visible'] != false)
        .toList();
    final strokeWeight = n['strokeWeight'] as num?;
    if (strokes != null &&
        strokes.isNotEmpty &&
        strokeWeight != null &&
        strokeWeight > 0) {
      final s = strokes.first as Map?;
      if (s != null && s['type'] == 'SOLID') {
        final c = s['color'] as Map?;
        if (c != null) {
          out['stroke'] = {
            'width': strokeWeight.toDouble(),
            'colorHex': _rgbToHex(c),
            'colorArgb': _argbHex(c, s['opacity'] as num?),
          };
        }
      }
    }
  }
  // 비-TEXT 노드의 fill 추출 — 단색(SOLID)은 hex+argb, 그라디언트는 stops/handles.
  // visible:false 페인트는 스킵하고 첫 "보이는" fill 을 쓴다 (codex 평가 M8 부분 반영;
  // BACKGROUND_BLUR 는 v3 에서 effects 블록이 추출. 다중 페인트 합성은 백로그).
  if (n['type'] != 'TEXT') {
    final fills = (n['fills'] as List?)
        ?.cast<Map<String, dynamic>>()
        .where((f) => f['visible'] != false)
        .toList();
    if (fills != null && fills.isNotEmpty) {
      final f = fills.first as Map?;
      if (f != null && f['type'] == 'SOLID') {
        final c = f['color'] as Map?;
        if (c != null) {
          out['fillHex'] = _rgbToHex(c);
          out['fillArgb'] = _argbHex(c, f['opacity'] as num?);
        }
      } else if (f != null &&
          (f['type'] as String? ?? '').startsWith('GRADIENT_')) {
        final stops = (f['gradientStops'] as List? ?? const [])
            .cast<Map<String, dynamic>>();
        final handles = (f['gradientHandlePositions'] as List? ?? const [])
            .cast<Map<String, dynamic>>();
        out['gradient'] = {
          'type': f['type'],
          'opacity': (f['opacity'] as num?)?.toDouble() ?? 1.0,
          'stops': [
            for (final s in stops)
              {
                'position': (s['position'] as num).toDouble(),
                'argb': _argbHex(s['color'] as Map, f['opacity'] as num?),
              },
          ],
          // [0]=begin, [1]=end, [2]=width 핸들 (Figma 좌표는 노드 비율 0~1).
          'handles': [
            for (final h in handles)
              {
                'x': (h['x'] as num).toDouble(),
                'y': (h['y'] as num).toDouble(),
              },
          ],
        };
      }
    }
  }
  // 이펙트 추출 — 보이는 DROP_SHADOW/INNER_SHADOW + BACKGROUND_BLUR/LAYER_BLUR
  // (schema v3 — codex 평가 M8 잔여 해소).
  final effects = n['effects'] as List?;
  if (effects != null && effects.isNotEmpty) {
    final shadows = <Map<String, dynamic>>[];
    final blurs = <Map<String, dynamic>>[];
    for (final e in effects.cast<Map<String, dynamic>>()) {
      final type = e['type'] as String? ?? '';
      if (e['visible'] == false) continue;
      if (type.contains('SHADOW')) {
        final offset = e['offset'] as Map? ?? const {'x': 0, 'y': 0};
        shadows.add({
          'type': type,
          'argb': _argbHex(e['color'] as Map, null),
          'offsetX': (offset['x'] as num).toDouble(),
          'offsetY': (offset['y'] as num).toDouble(),
          'radius': ((e['radius'] as num?) ?? 0).toDouble(),
          if (e['spread'] != null) 'spread': (e['spread'] as num).toDouble(),
        });
      } else if (type == 'BACKGROUND_BLUR' || type == 'LAYER_BLUR') {
        blurs.add({
          'type': type,
          'radius': ((e['radius'] as num?) ?? 0).toDouble(),
        });
      }
    }
    if (shadows.isNotEmpty) out['shadows'] = shadows;
    if (blurs.isNotEmpty) out['blurs'] = blurs;
  }
  // 레이아웃 그리드 (GRID 스타일 소스 노드 / 프레임의 그리드 설정).
  final grids = n['layoutGrids'] as List?;
  if (grids != null && grids.isNotEmpty) {
    out['layoutGrids'] = [
      for (final g in grids.cast<Map<String, dynamic>>())
        {
          'pattern': g['pattern'],
          if (g['alignment'] != null) 'alignment': g['alignment'],
          if (g['sectionSize'] != null)
            'sectionSize': (g['sectionSize'] as num).toDouble(),
          if (g['count'] != null) 'count': g['count'],
          if (g['gutterSize'] != null)
            'gutterSize': (g['gutterSize'] as num).toDouble(),
          if (g['offset'] != null) 'offset': (g['offset'] as num).toDouble(),
        },
    ];
  }
  if (n.containsKey('layoutMode') && n['layoutMode'] != 'NONE') {
    out['autoLayout'] = {
      'mode': n['layoutMode'],
      if (n['itemSpacing'] != null)
        'itemSpacing': (n['itemSpacing'] as num).toDouble(),
      if (n['paddingLeft'] != null)
        'paddingLeft': (n['paddingLeft'] as num).toDouble(),
      if (n['paddingTop'] != null)
        'paddingTop': (n['paddingTop'] as num).toDouble(),
      if (n['paddingRight'] != null)
        'paddingRight': (n['paddingRight'] as num).toDouble(),
      if (n['paddingBottom'] != null)
        'paddingBottom': (n['paddingBottom'] as num).toDouble(),
      if (n['counterAxisAlignItems'] != null)
        'counterAxisAlignItems': n['counterAxisAlignItems'],
    };
  }
  if (n['type'] == 'TEXT') {
    final s = (n['style'] as Map?) ?? {};
    out['characters'] = n['characters'];
    out['style'] = {
      'fontFamily': s['fontFamily'],
      // ⚠️ **PostScript 이름을 같이 싣는다.** Figma 의 `fontWeight` 는 폰트 파일이 스스로
      //   보고하는 `OS/2.usWeightClass` 라, 한 패밀리의 두 웨이트가 같은 값을 선언하면
      //   Regular 와 Bold 가 **구분되지 않는다**(순천체 R·B 가 실제로 둘 다 400 이다).
      //   그때 굵기를 되찾을 수 있는 유일한 사실이 PostScript 이름(`SuncheonR`/`SuncheonB`)이다.
      'fontPostScriptName': s['fontPostScriptName'],
      'fontWeight': s['fontWeight'],
      'fontSize': (s['fontSize'] as num?)?.toDouble(),
      'lineHeightPx': (s['lineHeightPx'] as num?)?.toDouble(),
      'letterSpacing': (s['letterSpacing'] as num?)?.toDouble(),
      'textAlign': s['textAlignHorizontal'],
    };
    // fill color (단색만)
    final fills = n['fills'] as List?;
    if (fills != null && fills.isNotEmpty) {
      final f = fills.first as Map?;
      if (f != null && f['type'] == 'SOLID') {
        final c = f['color'] as Map?;
        if (c != null) {
          out['style']['fill'] = _rgbToHex(c);
          out['style']['fillArgb'] = _argbHex(c, f['opacity'] as num?);
        }
      }
    }
    // fake-bold 감지: fill ≈ stroke + strokeWeight ≤ 1.0
    final strokes = n['strokes'] as List?;
    final strokeWeight = n['strokeWeight'] as num?;
    if (strokes != null &&
        strokes.isNotEmpty &&
        strokeWeight != null &&
        strokeWeight <= 1.0) {
      final sc = (strokes.first as Map?)?['color'] as Map?;
      if (sc != null) {
        final strokeHex = _rgbToHex(sc);
        if (strokeHex == out['style']['fill']) {
          out['fakeBold'] = {'strokeWidth': strokeWeight.toDouble()};
        }
      }
    }
    // character overrides (부분 굵기 등)
    final overrides = n['characterStyleOverrides'] as List?;
    final styleTable = n['styleOverrideTable'] as Map?;
    if (overrides != null &&
        overrides.isNotEmpty &&
        overrides.any((e) => (e as num) != 0)) {
      final runs = <Map<String, dynamic>>[];
      final chars = (n['characters'] as String?) ?? '';
      int? currentOverride;
      var start = 0;
      for (var i = 0; i <= overrides.length; i++) {
        final curr = i == overrides.length
            ? null
            : (overrides[i] as num).toInt();
        if (curr != currentOverride) {
          if (currentOverride != null) {
            final styleDelta = (styleTable?['$currentOverride'] as Map?)
                ?.cast<String, dynamic>();
            runs.add({
              'start': start,
              'end': i,
              'text': chars.substring(start, i),
              if (styleDelta != null) 'override': styleDelta,
            });
          }
          currentOverride = curr;
          start = i;
        }
      }
      out['textRuns'] = runs;
    }
  }
  if (includeChildren && n['children'] is List) {
    out['children'] = (n['children'] as List)
        .cast<Map<String, dynamic>>()
        .map((c) => _extractNode(c, includeChildren: true))
        .toList();
  }
  return out;
}

/// AARRGGBB 8자리 hex — Figma color.a 와 fill/effect 의 opacity 를 합성한다.
/// Dart 생성 시 `0x` 접두로 그대로 int 리터럴이 된다.
String _argbHex(Map<dynamic, dynamic> c, num? opacity) {
  int ch(num v) => (v * 255).round().clamp(0, 255);
  final a = ((c['a'] as num? ?? 1) * (opacity ?? 1));
  String h(int v) => v.toRadixString(16).padLeft(2, '0').toUpperCase();
  return '${h(ch(a))}${h(ch(c['r'] as num))}'
      '${h(ch(c['g'] as num))}${h(ch(c['b'] as num))}';
}

String _rgbToHex(Map<dynamic, dynamic> c) {
  int ch(num v) => (v * 255).round().clamp(0, 255);
  final r = ch(c['r'] as num);
  final g = ch(c['g'] as num);
  final b = ch(c['b'] as num);
  return '#${r.toRadixString(16).padLeft(2, '0').toUpperCase()}'
      '${g.toRadixString(16).padLeft(2, '0').toUpperCase()}'
      '${b.toRadixString(16).padLeft(2, '0').toUpperCase()}';
}

String _generateDart(
  String slug,
  Map<String, dynamic> snapshot,
  ProjectPaths paths,
) {
  final className = _toClassName(slug);
  final buf = StringBuffer();
  buf.writeln('// GENERATED FILE — DO NOT EDIT.');
  buf.writeln('// Source: ${paths.rel('${paths.snapshotDir}/$slug.json')}');
  buf.writeln('// fetchedAt: ${snapshot['fetchedAt']}');
  buf.writeln('// figmaFile: ${snapshot['figmaFile']}');
  buf.writeln(
    '// Regenerate: cd <figma-sync 스킬>/tool && dart run bin/figma_sync.dart --slug $slug',
  );
  buf.writeln('//');
  // very_good_analysis 기준 — 생성 파일에서 의미 없는 스타일 린트만 끈다
  // (경계 린트 harness_lints 는 끄지 않음; ci.yml/local_ci 의 우회금지 grep 도
  // 6개 경계 룰명만 검사하므로 이 목록과 충돌 없음).
  buf.writeln(
    '// ignore_for_file: constant_identifier_names, lines_longer_than_80_chars',
  );
  buf.writeln(
    '// ignore_for_file: prefer_int_literals, unnecessary_library_directive',
  );
  buf.writeln('library;');
  buf.writeln();
  buf.writeln('/// Figma 실측값에서 자동 생성된 상수. 위젯 코드는 이 상수만 참조하라.');
  buf.writeln('/// 값 변경하려면 Figma 에서 수정 후 `figma_sync.dart` 를 다시 실행한다.');
  buf.writeln('abstract final class $className {');
  final screens = snapshot['screens'] as Map;
  for (final screenEntry in screens.entries) {
    final screenKey = screenEntry.key as String;
    final screenData = screenEntry.value as Map<String, dynamic>;
    buf.writeln();
    buf.writeln('  // ═══════════════════════════════════════════════════════');
    buf.writeln('  // $screenKey  (root ${screenData['rootNodeId']})');
    buf.writeln('  // ═══════════════════════════════════════════════════════');
    final elements = screenData['elements'] as Map<String, dynamic>;
    for (final elemEntry in elements.entries) {
      final elemKey = elemEntry.key;
      final elem = elemEntry.value as Map<String, dynamic>;
      final prefix = '${_camel(screenKey)}_${_camel(elemKey)}';
      buf.writeln();
      buf.writeln(
        '  // ─── $screenKey.$elemKey (${elem['type']}, ${elem['nodeId']}) ───',
      );
      final bbox = elem['bbox'] as Map?;
      if (bbox != null) {
        buf.writeln('  static const double ${prefix}_w = ${_num(bbox['w'])};');
        buf.writeln('  static const double ${prefix}_h = ${_num(bbox['h'])};');
      }
      if (elem['cornerRadius'] != null) {
        buf.writeln(
          '  static const double ${prefix}_cornerRadius = ${_num(elem['cornerRadius'])};',
        );
      }
      // border (stroke) 토큰
      final stroke = elem['stroke'] as Map?;
      if (stroke != null) {
        buf.writeln(
          '  static const double ${prefix}_strokeWidth = ${_num(stroke['width'])};',
        );
        buf.writeln(
          "  static const String ${prefix}_strokeColorHex = '${stroke['colorHex']}';",
        );
        if (stroke['colorArgb'] != null) {
          buf.writeln(
            '  static const int ${prefix}_strokeColorArgb = 0x${stroke['colorArgb']};',
          );
        }
      }
      // 비-TEXT 노드의 fill (배경 색) — argb 는 Color(0x..) 로 바로 쓰는 용도.
      // labelFill 이 있으면 견본 칠 대신 표 글자 값을 쓴다(config labelFills — `_readLabelFills`).
      final labelFill = elem['labelFill'] as Map?;
      if (labelFill != null) {
        // «#RRGGBB» 글자는 가리킬 원색이 없어 `primitive` 가 없다(`_resolveLabelFill`).
        final via = labelFill['primitive'] == null
            ? ''
            : ' = ${labelFill['primitive']}';
        buf.writeln(
          '  // ⚠️ 표 글자를 따른다(config labelFills): «${labelFill['label']}»'
          '$via → 0x${labelFill['fillArgb']}.',
        );
        buf.writeln(
          '  //    Figma 견본 칠은 ${elem['fillHex']} (0x${elem['fillArgb']}). '
          '${labelFill['reason']}',
        );
      }
      final fillHex = labelFill?['fillHex'] ?? elem['fillHex'];
      final fillArgb = labelFill?['fillArgb'] ?? elem['fillArgb'];
      if (fillHex != null) {
        buf.writeln("  static const String ${prefix}_fillHex = '$fillHex';");
      }
      if (fillArgb != null) {
        buf.writeln('  static const int ${prefix}_fillArgb = 0x$fillArgb;');
      }
      // 그라디언트 fill — stops(색/위치) + begin/end 핸들(노드 비율 0~1 좌표).
      // stop 별 스칼라 상수(`_gradientColor{i}Argb`/`_gradientStop{i}`)를 함께
      // 방출한다 — const List 인덱싱은 const 가 아니어서, 시맨틱 레이어가
      // const LinearGradient 를 만들 때 손 복제 대신 스칼라를 참조하게(codex M4).
      // 핸들/stop 위치는 픽셀이 아니라 비율 좌표라 2자리 반올림이 정밀도를
      // 깨뜨림(codex M5) → _ratio(6자리) 사용.
      final gradient = elem['gradient'] as Map?;
      if (gradient != null) {
        final stops = (gradient['stops'] as List).cast<Map<String, dynamic>>();
        final handles = (gradient['handles'] as List)
            .cast<Map<String, dynamic>>();
        buf.writeln(
          "  static const String ${prefix}_gradientType = '${gradient['type']}';",
        );
        buf.writeln(
          '  static const List<int> ${prefix}_gradientColors = '
          '[${stops.map((s) => '0x${s['argb']}').join(', ')}];',
        );
        buf.writeln(
          '  static const List<double> ${prefix}_gradientStops = '
          '[${stops.map((s) => _ratio(s['position'])).join(', ')}];',
        );
        for (var i = 0; i < stops.length; i++) {
          buf.writeln(
            '  static const int ${prefix}_gradientColor${i}Argb = '
            '0x${stops[i]['argb']};',
          );
          buf.writeln(
            '  static const double ${prefix}_gradientStop$i = '
            '${_ratio(stops[i]['position'])};',
          );
        }
        if (handles.length >= 2) {
          buf.writeln(
            '  static const double ${prefix}_gradientBeginX = ${_ratio(handles[0]['x'])};',
          );
          buf.writeln(
            '  static const double ${prefix}_gradientBeginY = ${_ratio(handles[0]['y'])};',
          );
          buf.writeln(
            '  static const double ${prefix}_gradientEndX = ${_ratio(handles[1]['x'])};',
          );
          buf.writeln(
            '  static const double ${prefix}_gradientEndY = ${_ratio(handles[1]['y'])};',
          );
        }
      }
      // 그림자 (DROP_SHADOW/INNER_SHADOW) — 인덱스 붙여 전부 방출.
      final shadows = (elem['shadows'] as List?)?.cast<Map<String, dynamic>>();
      if (shadows != null) {
        for (var i = 0; i < shadows.length; i++) {
          final s = shadows[i];
          buf.writeln(
            '  static const int ${prefix}_shadow${i}ColorArgb = 0x${s['argb']};',
          );
          buf.writeln(
            '  static const double ${prefix}_shadow${i}OffsetX = ${_num(s['offsetX'])};',
          );
          buf.writeln(
            '  static const double ${prefix}_shadow${i}OffsetY = ${_num(s['offsetY'])};',
          );
          buf.writeln(
            '  static const double ${prefix}_shadow${i}Radius = ${_num(s['radius'])};',
          );
          if (s['spread'] != null) {
            buf.writeln(
              '  static const double ${prefix}_shadow${i}Spread = ${_num(s['spread'])};',
            );
          }
        }
      }
      // 블러 (BACKGROUND_BLUR/LAYER_BLUR) — 인덱스 붙여 전부 방출.
      // radius 는 Figma 픽셀 치수 — Flutter ImageFilter.blur 의 sigma 변환은
      // 위젯 구현에서 한다 (여기서 굽지 않는다).
      final blurs = (elem['blurs'] as List?)?.cast<Map<String, dynamic>>();
      if (blurs != null) {
        for (var i = 0; i < blurs.length; i++) {
          final b = blurs[i];
          buf.writeln(
            "  static const String ${prefix}_blur${i}Type = '${b['type']}';",
          );
          buf.writeln(
            '  static const double ${prefix}_blur${i}Radius = ${_num(b['radius'])};',
          );
        }
      }
      // 레이아웃 그리드 — 인덱스 붙여 전부 방출.
      final layoutGrids = (elem['layoutGrids'] as List?)
          ?.cast<Map<String, dynamic>>();
      if (layoutGrids != null) {
        for (var i = 0; i < layoutGrids.length; i++) {
          final g = layoutGrids[i];
          buf.writeln(
            "  static const String ${prefix}_grid${i}Pattern = '${g['pattern']}';",
          );
          if (g['alignment'] != null) {
            buf.writeln(
              "  static const String ${prefix}_grid${i}Alignment = '${g['alignment']}';",
            );
          }
          if (g['count'] != null) {
            buf.writeln(
              '  static const int ${prefix}_grid${i}Count = ${g['count']};',
            );
          }
          if (g['sectionSize'] != null) {
            buf.writeln(
              '  static const double ${prefix}_grid${i}SectionSize = ${_num(g['sectionSize'])};',
            );
          }
          if (g['gutterSize'] != null) {
            buf.writeln(
              '  static const double ${prefix}_grid${i}GutterSize = ${_num(g['gutterSize'])};',
            );
          }
          if (g['offset'] != null) {
            buf.writeln(
              '  static const double ${prefix}_grid${i}Offset = ${_num(g['offset'])};',
            );
          }
        }
      }
      final al = elem['autoLayout'] as Map?;
      if (al != null) {
        if (al['itemSpacing'] != null) {
          buf.writeln(
            '  static const double ${prefix}_itemSpacing = ${_num(al['itemSpacing'])};',
          );
        }
        if (al['paddingLeft'] != null)
          buf.writeln(
            '  static const double ${prefix}_paddingLeft = ${_num(al['paddingLeft'])};',
          );
        if (al['paddingTop'] != null)
          buf.writeln(
            '  static const double ${prefix}_paddingTop = ${_num(al['paddingTop'])};',
          );
        if (al['paddingRight'] != null)
          buf.writeln(
            '  static const double ${prefix}_paddingRight = ${_num(al['paddingRight'])};',
          );
        if (al['paddingBottom'] != null)
          buf.writeln(
            '  static const double ${prefix}_paddingBottom = ${_num(al['paddingBottom'])};',
          );
      }
      final style = elem['style'] as Map?;
      if (style != null) {
        if (style['fontFamily'] != null)
          buf.writeln(
            "  static const String ${prefix}_fontFamily = '${style['fontFamily']}';",
          );
        if (style['fontPostScriptName'] != null)
          buf.writeln(
            "  static const String ${prefix}_fontPostScriptName = "
            "'${style['fontPostScriptName']}';",
          );
        if (style['fontWeight'] != null)
          buf.writeln(
            '  static const int ${prefix}_fontWeight = ${style['fontWeight']};',
          );
        if (style['fontSize'] != null)
          buf.writeln(
            '  static const double ${prefix}_fontSize = ${_num(style['fontSize'])};',
          );
        if (style['lineHeightPx'] != null)
          buf.writeln(
            '  static const double ${prefix}_lineHeightPx = ${_num(style['lineHeightPx'])};',
          );
        if (style['letterSpacing'] != null)
          buf.writeln(
            '  static const double ${prefix}_letterSpacing = ${_num(style['letterSpacing'])};',
          );
        if (style['fill'] != null)
          buf.writeln(
            "  static const String ${prefix}_fillHex = '${style['fill']}';",
          );
        if (style['fillArgb'] != null)
          buf.writeln(
            '  static const int ${prefix}_textColorArgb = 0x${style['fillArgb']};',
          );
      }
      if (elem['fakeBold'] != null) {
        final fb = elem['fakeBold'] as Map;
        buf.writeln('  static const bool ${prefix}_fakeBold = true;');
        buf.writeln(
          '  static const double ${prefix}_fakeBoldStroke = ${_num(fb['strokeWidth'])};',
        );
      }
      final runs = elem['textRuns'] as List?;
      if (runs != null && runs.isNotEmpty) {
        for (var i = 0; i < runs.length; i++) {
          final r = runs[i] as Map;
          buf.writeln(
            '  static const int ${prefix}_run${i}Start = ${r['start']};',
          );
          buf.writeln('  static const int ${prefix}_run${i}End = ${r['end']};');
          final ov = r['override'] as Map?;
          if (ov != null && ov['fontWeight'] != null) {
            buf.writeln(
              '  static const int ${prefix}_run${i}FontWeight = ${ov['fontWeight']};',
            );
          }
        }
      }
    }
  }
  buf.writeln();
  buf.writeln('  // ─── metadata ───');
  buf.writeln("  static const String figmaFile = '${snapshot['figmaFile']}';");
  buf.writeln("  static const String fetchedAt = '${snapshot['fetchedAt']}';");
  buf.writeln(
    '  static const int schemaVersion = ${snapshot['schemaVersion']};',
  );
  buf.writeln('}');
  return buf.toString();
}

String _num(dynamic v) {
  if (v is num) {
    // Figma API 는 10 을 10.000000953674316 처럼 돌려준다. 픽셀 치수는
    // 소수 2자리로 반올림 (비율 좌표는 _ratio 사용 — 2자리는 정밀도 손실).
    final rounded = (v * 100).round() / 100;
    if (rounded == rounded.toInt()) return '${rounded.toInt()}.0';
    return rounded.toString();
  }
  return v.toString();
}

/// 0~1 비율 좌표/위치(그라디언트 핸들·stop)용 — 6자리 보존 (codex M5).
String _ratio(dynamic v) {
  if (v is num) {
    final rounded = (v * 1000000).round() / 1000000;
    if (rounded == rounded.toInt()) return '${rounded.toInt()}.0';
    return rounded.toString();
  }
  return v.toString();
}

String _camel(String s) {
  final parts = s.split(RegExp(r'[-_ ]'));
  if (parts.isEmpty) return s;
  return parts.first +
      parts
          .skip(1)
          .map((p) => p.isEmpty ? '' : p[0].toUpperCase() + p.substring(1))
          .join();
}

String _toClassName(String slug) {
  final parts = slug.split('-');
  return '${parts.map((p) => p.isEmpty ? '' : p[0].toUpperCase() + p.substring(1)).join()}Tokens';
}
