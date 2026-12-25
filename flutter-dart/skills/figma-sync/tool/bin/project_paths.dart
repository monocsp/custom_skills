// 프로젝트 루트·산출물 경로 해석 — figma_sync · sync_icons · extract_doc 세 도구가 함께 쓴다.
//
// 왜 따로 두나: 이 스킬은 프로젝트 안(`.claude/skills/figma-sync`)에도, 전역(`~/.claude/skills` 심볼릭 링크)에도
//   설치된다. `dart run` 은 이 도구의 pubspec 이 있는 `tool/` 에서 돌아야 하므로 cwd 로 프로젝트를 알 수 없다.
//   예전처럼 «위로 올라가며 CLAUDE.md 가 있는 곳» 을 루트로 잡으면 전역 설치에서 스킬 저장소를 프로젝트로
//   착각해 거기에 산출물을 쓴다. 그래서 develop-looping-process 의 `dlp.py` 와 같은 순서로 찾는다.
//
// 루트 순서: `--root <dir>` → 환경변수 `DLP_ROOT` → cwd 에서 위로 `.dlp/config.json` → cwd 에서 위로 Flutter 앱
//   (`pubspec.yaml` 과 `lib/` 가 함께 있는 폴더. 이 도구의 tool/ 은 lib/ 가 없어 걸리지 않는다). 못 찾으면 exit 64.
// 경로: 루트의 `.dlp/config.json` 에서 읽고, 없으면 기본값.
//   figma_snapshot_dir           기본 docs/figma-snapshots      (snapshot JSON · 아이콘 manifest)
//   layout.design_system_root    기본 lib/design_system         (generated/{slug}_tokens.dart · app_icons.dart)
//   private_dir                  기본 docs/designs              (extract_doc 기본 출력 — gitignored)
//   figma_config_dir             기본 이 도구의 tool/config      (role map figma-snapshot-{slug}.json)
//   `--config-dir <dir>` 를 주면 figma_config_dir 보다 앞선다.

import 'dart:convert';
import 'dart:io';

class ProjectPaths {
  ProjectPaths._(this.root, this._cfg, this._toolDir, this._configDirArg);

  /// 프로젝트 루트(절대 경로).
  final String root;
  final Map<String, dynamic> _cfg;
  final String _toolDir;
  final String? _configDirArg;

  /// 인자·환경·cwd 로 프로젝트를 찾는다. 못 찾으면 안내를 찍고 exit 64.
  static ProjectPaths resolve(List<String> args) {
    final root = _findRoot(_argValue(args, '--root'));
    if (root == null) {
      stderr.writeln(
        '❌ 프로젝트 루트를 못 찾음 — `--root <프로젝트>` 를 주거나 `DLP_ROOT=<프로젝트>` 로 실행한다.\n'
        '   (cwd 위로 .dlp/config.json 도, pubspec.yaml+lib/ 인 Flutter 앱도 없다)',
      );
      exit(64);
    }
    return ProjectPaths._(
      root,
      _readConfig(root),
      _findToolDir(),
      _argValue(args, '--config-dir'),
    );
  }

  String get snapshotDir =>
      _abs(_str('figma_snapshot_dir') ?? 'docs/figma-snapshots');
  String get designSystemRoot =>
      _abs(_layout('design_system_root') ?? 'lib/design_system');
  String get privateDir => _abs(_str('private_dir') ?? 'docs/designs');
  String get iconAssetDir => '$root/assets/icons';

  /// role map 폴더 — `--config-dir` → 설정 figma_config_dir → 이 도구의 tool/config.
  String get configDir {
    final a = _configDirArg;
    if (a != null && a.isNotEmpty) return _abs(a);
    final c = _str('figma_config_dir');
    if (c != null) return _abs(c);
    return '$_toolDir/config';
  }

  /// 루트 기준 상대 경로(생성 파일 머리말용). 루트 밖이면 그대로.
  String rel(String path) =>
      path.startsWith('$root/') ? path.substring(root.length + 1) : path;

  String _abs(String p) => p.startsWith('/') ? p : '$root/$p';

  String? _str(String key) {
    final v = _cfg[key];
    return v is String && v.isNotEmpty ? v : null;
  }

  String? _layout(String key) {
    final l = _cfg['layout'];
    if (l is Map && l[key] is String && (l[key] as String).isNotEmpty) {
      return l[key] as String;
    }
    return _str('layout.$key');
  }

  static String? _findRoot(String? arg) {
    if (arg != null && arg.isNotEmpty) return Directory(arg).absolute.path;
    final env = Platform.environment['DLP_ROOT'];
    if (env != null && env.isNotEmpty) return Directory(env).absolute.path;
    final start = Directory.current.absolute;
    for (var d = start; ; d = d.parent) {
      if (File('${d.path}/.dlp/config.json').existsSync()) return d.path;
      if (d.parent.path == d.path) break;
    }
    for (var d = start; ; d = d.parent) {
      if (File('${d.path}/pubspec.yaml').existsSync() &&
          Directory('${d.path}/lib').existsSync()) {
        return d.path;
      }
      if (d.parent.path == d.path) break;
    }
    return null;
  }

  static Map<String, dynamic> _readConfig(String root) {
    final f = File('$root/.dlp/config.json');
    if (!f.existsSync()) return const {};
    try {
      final v = jsonDecode(f.readAsStringSync());
      return v is Map<String, dynamic> ? v : const {};
    } on FormatException catch (e) {
      stderr.writeln('❌ ${f.path} 파싱 실패 — $e');
      exit(64);
    }
  }

  /// 이 도구의 tool/ 폴더. `dart run bin/x.dart` 면 스크립트 위치로, 아니면 cwd 로 안다.
  static String _findToolDir() {
    final cands = <Directory>[];
    try {
      final s = Platform.script;
      if (s.scheme == 'file' && s.path.endsWith('.dart')) {
        cands.add(File(s.toFilePath()).parent.parent);
      }
    } on Object {
      // 스냅샷 실행 등 — cwd 로 넘어간다.
    }
    cands.add(Directory.current);
    for (final d in cands) {
      if (File('${d.path}/bin/figma_sync.dart').existsSync()) {
        return d.absolute.path;
      }
    }
    return Directory.current.absolute.path;
  }
}

/// `.env` 를 실행 위치에서 위로 5단계까지 탐색 — 스킬 폴더(figma-sync/.env) 우선, 그 위 `.env` 는 fallback.
/// 세 도구가 같은 규약을 쓴다. 파일이 없으면 빈 맵(환경변수 FIGMA_TOKEN·FIGMA_FILE_KEY 로 받는다).
Map<String, String> loadDotEnv() {
  var dir = Directory.current;
  for (var depth = 0; depth < 5; depth++) {
    final env = File('${dir.path}/.env');
    if (env.existsSync()) {
      final out = <String, String>{};
      for (final line in env.readAsLinesSync()) {
        final s = line.trim();
        if (s.isEmpty || s.startsWith('#')) continue;
        final eq = s.indexOf('=');
        if (eq < 0) continue;
        out[s.substring(0, eq).trim()] = s
            .substring(eq + 1)
            .trim()
            .replaceAll('"', '')
            .replaceAll("'", '');
      }
      return out;
    }
    dir = dir.parent;
  }
  return {};
}

/// `.env` 값 → 없으면 환경변수.
String? envValue(Map<String, String> env, String key) {
  final v = env[key];
  if (v != null && v.isNotEmpty) return v;
  final e = Platform.environment[key];
  return e != null && e.isNotEmpty ? e : null;
}

String? _argValue(List<String> args, String name) {
  for (var i = 0; i < args.length; i++) {
    if (args[i] == name && i + 1 < args.length) return args[i + 1];
    if (args[i].startsWith('$name=')) return args[i].substring(name.length + 1);
  }
  return null;
}
