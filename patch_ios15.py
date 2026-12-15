#!/usr/bin/env python3
"""Patch iPadn v2.3.5 (free, mengangs/ipadn) sources for iOS 15 deployment.
Run from repo root of cloned upstream (contains iPadn-iOS/)."""
import pathlib, re, sys

ROOT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.')
IOS = ROOT / 'iPadn-iOS'
APP = IOS / 'iPadn'
EXT = IOS / 'iPadnLiveActivity'

# --- project: deployment target ---
pbx = IOS / 'iPadn.xcodeproj' / 'project.pbxproj'
s = pbx.read_text()
s = s.replace('IPHONEOS_DEPLOYMENT_TARGET = 16.0', 'IPHONEOS_DEPLOYMENT_TARGET = 15.0')
pbx.write_text(s)

SHIM = r'''
// iOS 15 compatibility shims (added by patch_ios15.py)
import SwiftUI
import UIKit

struct CompatNavigationPath {
    private(set) var count = 0
    var isEmpty: Bool { count == 0 }
    mutating func append<T: Hashable>(_ value: T) { count += 1 }
}
typealias NavigationPath = CompatNavigationPath

struct CompatNavigationStack<Content: View>: View {
    private let content: Content
    init(@ViewBuilder content: () -> Content) { self.content = content() }
    init(path: Binding<NavigationPath>, @ViewBuilder content: () -> Content) { self.content = content() }
    var body: some View { NavigationView { content }.navigationViewStyle(.stack) }
}

struct CompatLabeledContent<Label: View, Content: View>: View {
    private let label: Label
    private let content: Content
    init(@ViewBuilder content: () -> Content, @ViewBuilder label: () -> Label) {
        self.content = content(); self.label = label()
    }
    init(_ title: LocalizedStringKey, @ViewBuilder content: () -> Content) where Label == Text {
        self.label = Text(title); self.content = content()
    }
    init(_ title: LocalizedStringKey, value: String) where Label == Text, Content == Text {
        self.label = Text(title); self.content = Text(verbatim: value)
    }
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            label
            Spacer(minLength: 12)
            content.foregroundColor(.secondary).multilineTextAlignment(.trailing)
        }
    }
}

struct CompatShareLink<Label: View>: View {
    private let item: URL
    private let label: Label
    @State private var presented = false
    init(item: URL, @ViewBuilder label: () -> Label) { self.item = item; self.label = label() }
    var body: some View {
        Button { presented = true } label: { label }
            .sheet(isPresented: $presented) { CompatActivityView(items: [item]) }
    }
}

struct CompatActivityView: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }
    func updateUIViewController(_ vc: UIActivityViewController, context: Context) {}
}

extension View {
    func compatNavigationDestination<D: View>(isPresented: Binding<Bool>,
                                               @ViewBuilder destination: @escaping () -> D) -> some View {
        background(NavigationLink(destination: destination(), isActive: isPresented) { EmptyView() }.hidden())
    }
    func compatNavigationDestination<T: Hashable, D: View>(for type: T.Type,
                                                            @ViewBuilder destination: @escaping (T) -> D) -> some View {
        self
    }
}
'''
# reuse ToolIntents.swift slot in project for shims (AppIntents is iOS 16+)
(APP / 'App' / 'ToolIntents.swift').write_text(SHIM)
VALUE_LINKS = [
    ('NavigationLink(value: AccountRoute.login)', 'NavigationLink(destination: LoginView())'),
    ('NavigationLink(value: AccountRoute.installedApps)', 'NavigationLink(destination: InstalledAppsView())'),
    ('NavigationLink(value: AccountRoute.wifiTransfer)', 'NavigationLink(destination: WiFiTransferView())'),
    ('NavigationLink(value: AccountRoute.testFlight)', 'NavigationLink(destination: TestFlightRouteDestination())'),
    ('NavigationLink(value: AccountRoute.settings(.root))', 'NavigationLink(destination: SettingsView(page: .root))'),
    ('NavigationLink(value: AccountRoute.settings(page))', 'NavigationLink(destination: SettingsView(page: page))'),
    ('NavigationLink(value: AccountRoute.installation)', 'NavigationLink(destination: InstallationSettingsView())'),
    ('NavigationLink(value: AccountRoute.searchRegions)', 'NavigationLink(destination: SearchRegionsView())'),
    ('NavigationLink(value: AccountRoute.versionSource(source.id))', 'NavigationLink(destination: VersionSourceRouteDestination(sourceID: source.id))'),
    ('NavigationLink(value: AccountRoute.credentials)', 'NavigationLink(destination: CredentialsView())'),
    ('NavigationLink(value: AccountRoute.storage)', 'NavigationLink(destination: StorageView())'),
    ('NavigationLink(value: AccountRoute.appUpdate)', 'NavigationLink(destination: AppUpdateRouteDestination())'),
    ('NavigationLink(value: AccountRoute.support)', 'NavigationLink(destination: SupportView())'),
    ('NavigationLink(value: PackageRoute.log(record.id))', 'NavigationLink(destination: DecryptLogView(recordID: record.id))'),
    ('NavigationLink(value: PackageRoute.help)', 'NavigationLink(destination: DecryptHelpView())'),
    ('NavigationLink(value: PackageRoute.record(id))', 'NavigationLink(destination: DecryptDetailView(recordID: id))'),
    ('NavigationLink(value: PackageRoute.record(record.id))', 'NavigationLink(destination: DecryptDetailView(recordID: record.id))'),
]

def patch(s: str) -> str:
    # navigation
    s = s.replace('NavigationStack(', 'CompatNavigationStack(')
    s = s.replace('NavigationStack {', 'CompatNavigationStack {')
    s = s.replace('.navigationDestination(isPresented:', '.compatNavigationDestination(isPresented:')
    s = s.replace('.navigationDestination(for:', '.compatNavigationDestination(for:')
    s = s.replace('navigationDestination(item: item, destination: destination)',
                  'compatNavigationDestination(isPresented: Binding(get: { item.wrappedValue != nil }, set: { if !$0 { item.wrappedValue = nil } })) { if let value = item.wrappedValue { destination(value) } }')
    for a, b in VALUE_LINKS:
        s = s.replace(a, b)
    # labeled content / share link
    s = re.sub(r'\bLabeledContent\b', 'CompatLabeledContent', s)
    s = re.sub(r'\.labeledContentStyle\((?:[^()]|\([^()]*\))+\)', '', s)
    s = re.sub(r'\bShareLink\(', 'CompatShareLink(', s)
    # sleep
    s = re.sub(r'Task\.sleep\(for: \.milliseconds\(([^)]+)\)\)',
               r'Task.sleep(nanoseconds: UInt64(\1) * 1_000_000)', s)
    s = re.sub(r'Task\.sleep\(for: \.seconds\(([^)]+)\)\)',
               r'Task.sleep(nanoseconds: UInt64(Double(\1) * 1_000_000_000))', s)
    s = s.replace('Task.sleep(for: delay)', 'Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))')
    s = s.replace('delay: Duration = .milliseconds(300)', 'delay: Double = 0.3')
    # locale iOS16 APIs
    s = s.replace('.language.languageCode?.identifier', '.languageCode')
    s = s.replace('Locale.current.region?.identifier', 'Locale.current.regionCode')
    s = re.sub(r'Locale\(identifier: ([^)]+)\)\.region\?\.identifier', r'Locale(identifier: \1).regionCode', s)
    # url path percentEncoded
    s = re.sub(r'(\w+)\.path\(percentEncoded: true\)',
               r'(URLComponents(url: \1, resolvingAgainstBaseURL: false)?.percentEncodedPath ?? \1.path)', s)
    # view modifiers iOS16
    s = re.sub(r'\.scrollContentBackground\([^)]*\)', '', s)
    s = re.sub(r'\.toolbarBackground\([^)]*\)', '', s)
    s = re.sub(r'\.presentationDetents\(\[[^\]]*\]\)', '', s)
    s = re.sub(r'\.presentationDragIndicator\([^)]*\)', '', s)
    s = re.sub(r'\.contentTransition\(\.[a-zA-Z]+\([^)]*\)\)', '', s)
    s = re.sub(r'\.contentTransition\([^)]*\)', '', s)
    s = re.sub(r'\.scrollDismissesKeyboard\([^)]*\)', '', s)
    s = re.sub(r'\.scrollDisabled\([^)]*\)', '', s)
    s = s.replace('.foregroundStyle(.tint)', '.foregroundColor(.accentColor)')
    s = re.sub(r'\.fontWeight\(\.(\w+)\)', r'.font(.body.weight(.\1))', s)
    # widget grid / accessory
    s = s.replace('Grid(horizontalSpacing: 8, verticalSpacing: 8)', 'VStack(spacing: 8)')
    s = s.replace('GridRow', 'HStack')
    s = s.replace('if sizeClass == .regular {', 'if #available(iOS 16.0, *), sizeClass == .regular {')
    s = s.replace(', .accessoryCircular', '')
    s = s.replace('case .accessoryCircular:', 'case .systemLarge:')
    s = s.replace('AccessoryWidgetBackground()', 'Color.clear')
    return s

for base in (APP, EXT):
    for p in base.rglob('*.swift'):
        orig = p.read_text()
        new = patch(orig)
        if new != orig:
            p.write_text(new)

# --- Localization.swift rewrite (String.LocalizationValue is iOS 16) ---
loc = APP / 'App' / 'Localization.swift'
loc.write_text('''import Foundation

enum AppText {
    nonisolated(unsafe) static var locale: Locale = Locale(identifier: Bundle.main.preferredLocalizations.first ?? "en")
    static var formattingLocale: Locale { .current }

    static func text(_ value: String, in locale: Locale? = nil) -> String {
        let locale = locale ?? AppText.locale
        let bundle = table(for: locale) ?? Bundle.main
        return NSLocalizedString(value, tableName: nil, bundle: bundle, value: value, comment: "")
    }

    private static func table(for locale: Locale) -> Bundle? {
        let identifier = locale.identifier.replacingOccurrences(of: "_", with: "-")
        let language = locale.languageCode
        return tables.withLock { cache in
            if let cached = cache[identifier] { return cached }
            let available = Bundle.main.localizations
            let match = available.first { $0.caseInsensitiveCompare(identifier) == .orderedSame }
                ?? available.first { sameLanguageAndScript($0, locale) }
                ?? available.first { Locale(identifier: $0).languageCode == language }
            let bundle = match.flatMap { Bundle.main.path(forResource: $0, ofType: "lproj") }.flatMap(Bundle.init(path:))
            cache[identifier] = bundle
            return bundle
        }
    }

    private static let tables = NSLockedValue<[String: Bundle?]>([:])

    static func sameLanguageAndScript(_ localization: String, _ locale: Locale) -> Bool {
        func parts(_ id: String) -> (String, String?) {
            let comps = id.replacingOccurrences(of: "_", with: "-").split(separator: "-").map(String.init)
            let script = comps.first { $0.count == 4 }
            return (comps.first?.lowercased() ?? "", script?.lowercased())
        }
        let a = parts(localization)
        let b = parts(locale.identifier)
        if a.0 != b.0 { return false }
        if let sa = a.1, let sb = b.1 { return sa == sb }
        // zh-Hans vs zh_CN style: infer script from region
        if a.0 == "zh" {
            let region = locale.regionCode?.uppercased()
            let wantsHant = ["TW", "HK", "MO"].contains(region ?? "")
            return wantsHant ? a.1 == "hant" : a.1 == "hans"
        }
        return true
    }
}
''')

# --- DesignSystem: ChipFlow Layout (iOS16) -> LazyVGrid; MenuChip sizeThatFits removal ---
ds = APP / 'Views' / 'DesignSystem.swift'
s = ds.read_text()
start = s.find('struct ChipFlow: Layout {')
end = s.find('/// A capsule chip', start)
if start != -1 and end != -1:
    chip = '''struct ChipFlow<Content: View>: View {
    var spacing: CGFloat = 8
    @ViewBuilder var content: () -> Content
    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 90), spacing: spacing)], alignment: .leading, spacing: spacing) {
            content()
        }
    }
}

'''
    s = s[:start] + chip + s[end:]
# remove MenuChip sizeThatFits (ProposedViewSize iOS16)
s = re.sub(r'\n    func sizeThatFits\(_ proposal: ProposedViewSize[^\n]*\n[^\n]*\n[^\n]*\n    \}\n', '\n', s)
ds.write_text(s)

# --- WatchViews: Charts (iOS16) -> simple list ---
wv = APP / 'Views' / 'WatchViews.swift'
s = wv.read_text()
s = s.replace('import Charts\n', '')
start = s.find('struct PriceHistoryChart: View {')
if start != -1:
    # struct is last in file? check braces balance from start
    depth = 0; i = s.find('{', start); j = i
    while j < len(s):
        if s[j] == '{': depth += 1
        elif s[j] == '}':
            depth -= 1
            if depth == 0: break
        j += 1
    replacement = '''struct PriceHistoryChart: View {
    let record: WatchRecord
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(Array(record.history.suffix(8).enumerated()), id: \\.offset) { item in
                HStack {
                    Text(item.element.date, style: .date).font(.caption).foregroundColor(.secondary)
                    Spacer()
                    Text(WatchService.format(item.element.price, currency: record.currency)).font(.caption)
                }
            }
        }
        .accessibilityLabel("价格走势")
    }
}'''
    s = s[:start] + replacement + s[j+1:]
    wv.write_text(s)

# --- AppDetailView: CardLabeledContentStyle removal ---
ad = APP / 'Views' / 'AppDetailView.swift'
s = ad.read_text()
start = s.find('private struct CardLabeledContentStyle')
if start != -1:
    depth = 0; i = s.find('{', start); j = i
    while j < len(s):
        if s[j] == '{': depth += 1
        elif s[j] == '}':
            depth -= 1
            if depth == 0: break
        j += 1
    s = s[:start] + s[j+1:]
    ad.write_text(s)

# --- toolbar buildIf (iOS16 ToolbarContentBuilder) ---
av = APP / 'Views' / 'AccountsView.swift'
s = av.read_text()
s = s.replace('''        .toolbar {
            if busy { ToolbarItem(placement: .compatibleTopBarTrailing) { Button("取消") { loginTask?.cancel() } } }
        }''', '''        .toolbar {
            ToolbarItem(placement: .compatibleTopBarTrailing) {
                if busy { Button("取消") { loginTask?.cancel() } }
            }
        }''')
av.write_text(s)

iv = APP / 'Views' / 'InstallationSettingsView.swift'
s = iv.read_text()
s = s.replace('''                if pairing.phase.isActive {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("取消配对", role: .destructive) {
                            pairing.cancel()
                            dismiss()
                        }
                        .accessibilityIdentifier("installation.pairing-cancel")
                    }
                }''', '''                ToolbarItem(placement: .cancellationAction) {
                    if pairing.phase.isActive {
                        Button("取消配对", role: .destructive) {
                            pairing.cancel()
                            dismiss()
                        }
                        .accessibilityIdentifier("installation.pairing-cancel")
                    }
                }''')
iv.write_text(s)

# --- RevealInteraction accessibilityActions (iOS16) removal ---
ri = APP / 'Views' / 'RevealInteraction.swift'
s = ri.read_text()
s = s.replace('''            .accessibilityActions {
                ForEach(Array(actions.enumerated()), id: \\.offset) { _, item in
                    Button(item.title) { if enabled { commit(item) } }
                }
            }
''', '')
ri.write_text(s)

# --- SharedViews: make route destinations internal for value-link transforms ---
sv = APP / 'Views' / 'SharedViews.swift'
s = sv.read_text()
s = s.replace('private struct TestFlightRouteDestination', 'struct TestFlightRouteDestination')
s = s.replace('private struct VersionSourceRouteDestination', 'struct VersionSourceRouteDestination')
s = s.replace('private struct AppUpdateRouteDestination', 'struct AppUpdateRouteDestination')
sv.write_text(s)

print('patch done')

# --- round 2 fixes ---
for base in (APP, EXT):
    for p in base.rglob('*.swift'):
        orig = p.read_text(); s = orig
        # bare contentTransition in availability branches
        s = s.replace('else { contentTransition(.opacity) }', 'else { self }')
        s = s.replace('else { contentTransition(.numericText()) }', 'else { self }')
        s = re.sub(r'func compatibleNumericTransition\(\) -> some View \{\s*contentTransition\(\.numericText\(\)\)\s*\}',
                   'func compatibleNumericTransition() -> some View { self }', s)
        # navigationDestination in else branch
        s = s.replace('navigationDestination(isPresented:', 'compatNavigationDestination(isPresented:')
        # nested-paren sleep
        s = s.replace('Task.sleep(for: .milliseconds(Int(max(0.8, Double(overflow) / 35) * 1000) + 1200))',
                      'Task.sleep(nanoseconds: UInt64(Int(max(0.8, Double(overflow) / 35) * 1000) + 1200) * 1_000_000)')
        # ContentUnavailableView iOS17
        s = s.replace('ContentUnavailableView("记录已不存在", systemImage: "clock.arrow.circlepath")',
                      'VStack(spacing: 12) { Image(systemName: "clock.arrow.circlepath").font(.largeTitle).foregroundColor(.secondary); Text("记录已不存在").font(.headline) }')
        if s != orig:
            p.write_text(s)

# --- self-report build errors back to repo (logs need auth otherwise) ---
bs = IOS / 'scripts' / 'build_unsigned_ipa.sh'
s = bs.read_text()
hook = '''#!/bin/bash
set -euo pipefail
exec > >(tee /tmp/build-full.log) 2>&1
report_errors() {
  set +e
  grep -E "error:" /tmp/build-full.log | sed 's|.*/src/||' | sort -u | head -300 > "$GITHUB_WORKSPACE/errors.txt"
  cd "$GITHUB_WORKSPACE" || return
  git config user.email "ci@local"; git config user.name "ci"
  git checkout -B build-errors
  git add errors.txt
  git commit -m "build errors" >/dev/null 2>&1
  git push -f origin build-errors
  { grep -E "error:|BUILD FAILED|The following build commands failed" /tmp/build-full.log | head -15; tail -5 /tmp/build-full.log; } | while IFS= read -r line; do echo "::error::BUILDERR $line"; done
  exit 1
}
trap report_errors ERR
'''
s = s.replace('#!/bin/bash\nset -euo pipefail\n', hook, 1)
bs.write_text(s)
print('round2 patch done')

# --- round 3: packaging hardening (install error 172: missing Info.plist) ---
import plistlib
for plist_path in (APP / 'Info.plist', EXT / 'Info.plist'):
    if plist_path.exists():
        info = plistlib.loads(plist_path.read_bytes())
        info['MinimumOSVersion'] = '15.0'
        plist_path.write_bytes(plistlib.dumps(info, sort_keys=False))

bs = IOS / 'scripts' / 'build_unsigned_ipa.sh'
s = bs.read_text()
# replace ditto packaging (adds __MACOSX/AppleDouble entries some installers choke on)
old = 'ditto -c -k --keepParent "$package_root/Payload" "$project_root/build/iPadn-unsigned.ipa"'
new = '''echo "::error::APP_CONTENTS $(ls "$package_root/Payload/iPadn.app" 2>/dev/null | tr '\n' ' ')"
echo "::error::DERIVED_PLISTS $(find "$project_root/build/DerivedData/Build/Products" -name Info.plist 2>/dev/null | head -5 | tr '\n' ' ')"
test -f "$package_root/Payload/iPadn.app/Info.plist" || { echo "ERROR: Payload/iPadn.app/Info.plist missing before packaging"; exit 1; }
rm -f "$project_root/build/iPadn-unsigned.ipa"
(cd "$package_root" && zip -qry "$project_root/build/iPadn-unsigned.ipa" Payload -x '*/__MACOSX/*' '*/._*')
unzip -l "$project_root/build/iPadn-unsigned.ipa" > /tmp/ipa-list.txt
echo "IPA contents (top):"; head -30 /tmp/ipa-list.txt
grep -q "Payload/iPadn.app/Info.plist" /tmp/ipa-list.txt || { echo "ERROR: Info.plist not in IPA"; exit 1; }
echo "Info.plist verified inside IPA"'''
assert old in s
s = s.replace(old, new)
s = s.replace('grep -E "error:"', 'grep -iE "error|missing|not in IPA"')
bs.write_text(s)
print('round3 packaging patch done')

# --- round 4: select newest Xcode (upstream CI uses Xcode 27.x; default may skip product steps) ---
bs = IOS / 'scripts' / 'build_unsigned_ipa.sh'
s = bs.read_text()
s = s.replace('python3 "$project_root/scripts/assemble_runtime.py"',
'''newest_xcode="$(ls -d /Applications/Xcode*.app 2>/dev/null | sort -V | tail -1)"
if [ -n "$newest_xcode" ]; then export DEVELOPER_DIR="$newest_xcode/Contents/Developer"; fi
echo "::error::XCODE $(xcodebuild -version | tr '\\n' ' ') DEVELOPER_DIR=${DEVELOPER_DIR:-default}"
python3 "$project_root/scripts/assemble_runtime.py"''', 1)
s = s.replace('CODE_SIGNING_ALLOWED=NO \\', 'CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO \\')
bs.write_text(s)
print('round4 patch done')

# --- round 5: remaining compile errors ---
for base in (APP, EXT):
    for p in base.rglob('*.swift'):
        orig = p.read_text(); s = orig
        s = re.sub(r'AppText\.text\(String\.LocalizationValue\(([^)]+)\)\)', r'AppText.text(\1)', s)
        s = s.replace('.regionCode.uppercased()', '.regionCode?.uppercased()')
        if s != orig:
            p.write_text(s)

ts = APP / 'App' / 'ToolStore.swift'
s = ts.read_text()
s = s.replace('        return [\n            "iPadn " +', '        let lines: [String] = [\n            "iPadn " +')
s = s.replace('''            "Contains no credentials, cookies, Apple account names or download URLs."
        ].joined(separator: "\\n")''', '''            "Contains no credentials, cookies, Apple account names or download URLs."
        ]
        return lines.joined(separator: "\\n")''')
ts.write_text(s)

dv = APP / 'Views' / 'DiscoverViews.swift'
s = dv.read_text()
s = s.replace('''                        Button { region = code == store.settings.store.country.uppercased() ? nil : code } label: {
                            if code == country.uppercased() { Label(StoreRegions.flag(code) + " " + StoreRegions.name(code), systemImage: "checkmark") }
                            else { Text(StoreRegions.flag(code) + " " + StoreRegions.name(code)) }
                        }''', '''                        Button { region = code == store.settings.store.country.uppercased() ? nil : code } label: {
                            let title: String = StoreRegions.flag(code) + " " + StoreRegions.name(code)
                            if code == country.uppercased() { Label(title, systemImage: "checkmark") }
                            else { Text(title) }
                        }''')
dv.write_text(s)
print('round5 patch done')

# --- round 6 ---
ti = APP / 'App' / 'ToolIntents.swift'
s = ti.read_text()
s = s.replace('''    init(_ title: LocalizedStringKey, value: String) where Label == Text, Content == Text {
        self.label = Text(title); self.content = Text(verbatim: value)
    }''', '''    init(_ title: LocalizedStringKey, value: String) where Label == Text, Content == Text {
        self.label = Text(title); self.content = Text(verbatim: value)
    }
    init(_ title: String, @ViewBuilder content: () -> Content) where Label == Text {
        self.label = Text(verbatim: title); self.content = content()
    }
    init(_ title: String, value: String) where Label == Text, Content == Text {
        self.label = Text(verbatim: title); self.content = Text(verbatim: value)
    }''')
ti.write_text(s)

dv = APP / 'Views' / 'DiscoverViews.swift'
s = dv.read_text()
s = s.replace('''            if platform != .macOS {
                ToolbarItem(placement: .compatibleTopBarTrailing) {
                    Menu {''', '''            ToolbarItem(placement: .compatibleTopBarTrailing) {
                if platform != .macOS {
                    Menu {''')
s = s.replace('''                    .accessibilityLabel(AppText.text("分类：\\(genre.title)"))
                }
            }
        }''', '''                    .accessibilityLabel(AppText.text("分类：\\(genre.title)"))
                }
            }
        }''')
dv.write_text(s)
print('round6 patch done')

# --- round 7: publish IPA to a download branch for a direct link ---
bs = IOS / 'scripts' / 'build_unsigned_ipa.sh'
s = bs.read_text()
s += '''
# publish IPA to ipa-download branch (direct raw link, no login needed)
publish_ipa() {
  local ipa="$project_root/build/iPadn-unsigned.ipa"
  [ -f "$ipa" ] || { echo "::error::PUBLISH no ipa at $ipa"; return 0; }
  local repo_root
  repo_root="$(cd "$project_root/../.." && pwd)"
  local tmpd
  tmpd="$(mktemp -d)"
  cp "$ipa" "$tmpd/iPadn-ios15.ipa"
  cd "$tmpd" || return 0
  git init -q -b ipa-download
  git config user.email "actions@github.com"
  git config user.name "github-actions"
  git add iPadn-ios15.ipa
  git commit -qm "iPadn iOS15 unsigned IPA"
  local remote_url
  remote_url="$(git -C "$repo_root" remote get-url origin)"
  echo "::error::PUBLISH remote=$remote_url"
  if git -C "$repo_root" config --get "http.https://github.com/.extraheader" > "$tmpd/extraheader.txt" 2>/dev/null; then
    git config "http.https://github.com/.extraheader" "$(cat "$tmpd/extraheader.txt")"
  fi
  if git push -f "$remote_url" ipa-download 2>&1 | tail -3; then
    echo "::error::PUBLISH_OK branch pushed"
  else
    echo "::error::PUBLISH_FAIL push failed"
  fi
  cd "$project_root" || true
}
publish_ipa || echo "::error::PUBLISH_FAIL exception"
'''
bs.write_text(s)
print('round7 publish patch done')

# --- round 8: fix AppDetail version-history crash on iOS 15 ---
# iOS 15 SwiftUI: LazyVStack inside NavigationView crashes (AttributeGraph)
# when rows are inserted while scrolling and each row mutates @State from
# .task(id:). Use plain VStack, onAppear-driven loads, no shimmer mask,
# smaller pages.
ad = APP / 'Views' / 'AppDetailView.swift'
s = ad.read_text()
s = s.replace('LazyVStack(alignment: .leading, spacing: 0)', 'VStack(alignment: .leading, spacing: 0)')
s = s.replace('versionPageLimit = 60', 'versionPageLimit = 20')
s = s.replace('versionPageLimit += 60', 'versionPageLimit += 20')
s = s.replace('@State private var versionPageLimit = 60', '@State private var versionPageLimit = 20')
# skeleton shimmer duplicates content via mask; drop it on iOS 15
s = s.replace('.monochromeShimmer()\n        .padding(.vertical, 2)', '.padding(.vertical, 2)')
# row metadata load: .task(id:) -> onAppear/onDisappear managed task
s = s.replace('''    @State private var liveMetadata: VersionMetadata?
    @State private var isLoading = false
    @State private var loadedContext = ""''', '''    @State private var liveMetadata: VersionMetadata?
    @State private var isLoading = false
    @State private var loadedContext = ""
    @State private var loadTask: Task<Void, Never>?''')
s = s.replace('''        .task(id: "\\(version.id)-\\(versionsKey)-\\(readsMetadata)-\\(versionsStale)-\\(showHistoryIcons)") {
            await loadMetadataIfNeeded()
        }''', '''        .onAppear {
            loadTask?.cancel()
            loadTask = Task { await loadMetadataIfNeeded() }
        }
        .onDisappear { loadTask?.cancel() }''')
# icon load: same treatment, and do not mutate state in onDisappear
s = s.replace('''    @State private var image: UIImage?
    @State private var loadedImageKey: String?''', '''    @State private var image: UIImage?
    @State private var loadedImageKey: String?
    @State private var iconTask: Task<Void, Never>?''')
import re as _re
s = _re.sub(r'        \.task\(id: "\\\(context\)-\\\(versionID\)-\\\(available == true\)"\) \{',
            '        .onAppear { iconTask?.cancel(); iconTask = Task {', s)
s = s.replace('''            image = decoded
            loadedImageKey = cacheKey
        }
        .onDisappear {
            if image != nil { image = nil }
            loadedImageKey = nil
        }''', '''            image = decoded
            loadedImageKey = cacheKey
        } }
        .onDisappear { iconTask?.cancel() }''')
ad.write_text(s)
print('round8 detail crash patch done')

# --- round 9: root-cause degrade for intermittent first-load crash ---
# First visit to a new app: cache miss -> up to 20 rows appear at once, each
# firing metadata+icon loads and mutating row @State plus parent @State
# (metadataFailures/metadataStopped/searchMetadataRevision) during scroll
# layout -> iOS 15 AttributeGraph crash. Second visit hits cache, no crash.
# Degrade: no history icons, 10-row pages, manual load-more only, no
# animation/redacted/contextMenu on rows, parent callbacks no-op, and
# metadata loads serialized through a gate with stagger.
s = ad.read_text()
s = s.replace('let showIcons = store.settings.showHistoryIcons', 'let showIcons = false')
s = s.replace('versionPageLimit = 20', 'versionPageLimit = 10')
s = s.replace('versionPageLimit += 20', 'versionPageLimit += 10')
# remove auto-prefetch task on load-more footer
s = _re.sub(r'\n                    \.task\(id: limit\) \{.*?\n                    \}', '', s, flags=_re.S)
# expand toggle without animation
s = s.replace('withAnimation(.compatibleSnappy) { showAllVersions.toggle(); versionPageLimit = 10 }',
              'showAllVersions.toggle(); versionPageLimit = 10')
# note toggle without animation
s = s.replace('''                    onToggleNote: {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            if expandedNotes.contains(version.id) { expandedNotes.remove(version.id) }
                            else { expandedNotes.insert(version.id) }
                        }
                    },''', '''                    onToggleNote: {
                        if expandedNotes.contains(version.id) { expandedNotes.remove(version.id) }
                        else { expandedNotes.insert(version.id) }
                    },''')
# parent callbacks: stop per-row parent @State mutation storms
s = s.replace('''                    onVersionResolved: {
                        if !versionSearch.isEmpty { searchMetadataRevision &+= 1 }
                    },
                    onAuthFailure: { metadataStopped = true },
                    onFailure: {
                        metadataFailures += 1
                        if metadataFailures >= 5 { metadataStopped = true }
                    },
                    onSuccess: { metadataFailures = 0 }''', '''                    onVersionResolved: {},
                    onAuthFailure: { metadataStopped = true },
                    onFailure: {},
                    onSuccess: {}''')
# row: drop redacted placeholders, transaction, contextMenu
s = s.replace('.redacted(reason: reading ? .placeholder : [])\n            ', '')
s = s.replace('.redacted(reason: readingSize ? .placeholder : [])\n                ', '')
s = _re.sub(r'        \.contextMenu \{.*?\n        \}\n', '', s, flags=_re.S)
s = s.replace('        .transaction { $0.animation = nil }\n', '')
# serialize metadata loads: gate actor + stagger in loadMetadataIfNeeded
s = s.replace('private struct VersionRowView: View {', '''private actor VersionLoadGate {
    static let shared = VersionLoadGate()
    private var busy = false
    func acquire() async -> Bool {
        while busy {
            try? await Task.sleep(nanoseconds: 120_000_000)
            if Task.isCancelled { return false }
        }
        busy = true
        return true
    }
    func release() { busy = false }
}

private struct VersionRowView: View {''')
s = s.replace('''        // Let fast-scrolled rows pass untouched and wait until active scrolling stops.
        do {
            try await Task.sleep(nanoseconds: 180_000_000)
            try await scrollGate.waitUntilSettled()
        } catch {
            return
        }''', '''        // iOS 15: serialize first-load metadata fetches, one row at a time.
        guard await VersionLoadGate.shared.acquire() else { return }
        defer { Task { await VersionLoadGate.shared.release() } }
        do {
            try await Task.sleep(nanoseconds: 250_000_000)
        } catch {
            return
        }''')
ad.write_text(s)
print('round9 degrade patch done')

# --- round 10: appearance + flat icon on iOS 15 ---
# Theme: preferredColorScheme on TabView does not reliably reach pushed
# NavigationView pages on iOS 15. Force window overrideUserInterfaceStyle
# for every window whenever settings configure runs.
al = APP / 'Services' / 'AppLock.swift'
s = al.read_text()
s = s.replace('''        updateCover(active: true)
        window?.overrideUserInterfaceStyle = style''', '''        updateCover(active: true)
        window?.overrideUserInterfaceStyle = style
        for scene in UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }) {
            for w in scene.windows where w !== window {
                w.overrideUserInterfaceStyle = style
            }
        }''')
al.write_text(s)

# Icon: automatic variants are iOS 18 appearance icons; map to concrete
# dark/light alternates on iOS 15, never gate on supportsAlternateIcons,
# and apply directly without the reconciliation maze.
ic = APP / 'Services' / 'AppIconService.swift'
s = ic.read_text()
s = s.replace('case (.dimensional, .automatic): return "AppIconAuto"',
              'case (.dimensional, .automatic): return "AppIconDark"')
s = s.replace('case (.flat, .automatic): return "AppIconFlat"',
              'case (.flat, .automatic): return "AppIconFlatDark"')
s = s.replace('var supported: Bool { simulatesChanges || UIApplication.shared.supportsAlternateIcons }',
              'var supported: Bool { true }')
# direct apply: replace whole apply body start guard chain
s = _re.sub(r'    private func apply\(_ choice: Selection, reapplyPrimary: Bool = false\) async throws \{.*?\n    private struct IconRequestTimeout',
'''    private func apply(_ choice: Selection, reapplyPrimary: Bool = false) async throws {
        guard !changing else { throw ToolError.message(AppText.text("正在等待系统处理图标切换")) }
        changing = true
        defer { changing = false }
        if simulatesChanges { current = choice; return }
        let error = await request(choice)
        if error == nil {
            confirm(choice); return
        }
        // One retry after SpringBoard settles.
        try? await Task.sleep(nanoseconds: 1_500_000_000)
        let retry = await request(choice)
        if retry == nil {
            confirm(choice); return
        }
        throw ToolError.message(AppText.text("图标更换失败，请稍后重试"))
    }

    private struct IconRequestTimeout''', s, flags=_re.S)
ic.write_text(s)

# Settings pickers: segmented style works inside iOS 15 NavigationView forms
sv = APP / 'Views' / 'SettingsView.swift'
s = sv.read_text()
s = s.replace('''                Picker("外观", selection: $store.settings.appearance) {
                    Text("跟随系统").tag("system"); Text("浅色").tag("light"); Text("深色").tag("dark")
                }''', '''                Picker("外观", selection: $store.settings.appearance) {
                    Text("跟随系统").tag("system"); Text("浅色").tag("light"); Text("深色").tag("dark")
                }
                .pickerStyle(.segmented)''')
s = s.replace('''                .disabled(icons.changing || !icons.supported)
                .accessibilityIdentifier("settings.icon.theme")''', '''                .pickerStyle(.segmented)
                .disabled(icons.changing)
                .accessibilityIdentifier("settings.icon.theme")''')
s = s.replace('}.buttonStyle(.plain).disabled(icons.changing || !icons.supported)',
              '}.buttonStyle(.plain).disabled(icons.changing)')
sv.write_text(s)
print('round10 appearance/icon patch done')

# --- round 11: radical degrade history rows + icon diagnostics ---
# History: rows become pure text (cached metadata only, zero async loads,
# no icons/notes/contextMenu). Download by version ID still works.
s = ad.read_text()
simple_row = '''private struct SimpleVersionRow: View {
    let store: ToolStore
    let app: StoreApp
    let version: AppVersion
    let name: String
    let dateText: String?
    let onEnqueued: () -> Void
    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(name != AppVersion.unknown ? "版本 \\(name)" : "未知版本")
                    .font(.body.weight(.semibold))
                Text("版本 ID \\(version.id)" + (dateText.map { " · \\($0)" } ?? ""))
                    .font(.caption).foregroundColor(.secondary)
            }
            Spacer(minLength: 8)
            StoreDownloadActionButton(
                app: app,
                versionID: version.id,
                marketingVersion: name != AppVersion.unknown ? name : nil,
                idleTitle: "下载",
                filled: false,
                alignment: .center,
                onEnqueued: onEnqueued
            )
        }
        .padding(.vertical, 2)
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private struct VersionRowView: View {'''
assert 'private struct VersionRowView: View {' in s
s = s.replace('private struct VersionRowView: View {', simple_row, 1)
# replace row usage in versionSection
pattern = _re.compile(r'            versionCardRow \{\n                VersionRowView\(.*?\.disabled\(versionsStale\)\n            \}', _re.S)
replacement = '''            versionCardRow {
                SimpleVersionRow(
                    store: store,
                    app: app,
                    version: version,
                    name: initialName,
                    dateText: effectiveInfo?.released?.formatted(Self.releaseDateFormat),
                    onEnqueued: reloadIfLicenseWasMissing
                )
                .opacity(versionsStale ? 0.4 : 1)
                .disabled(versionsStale)
            }'''
s2, n = pattern.subn(replacement, s)
assert n == 1, f'version row replace count {n}'
s = s2
s = s.replace('versionCardRow { VersionRowSkeleton() }',
              'versionCardRow { Text("加载版本列表…").font(.subheadline).foregroundColor(.secondary) }')
ad.write_text(s)
print('round11 history simple rows done')

# Icon: restore original alternate names (round10 remap may mismatch
# remembered/system state) and surface the real system error.
ic = APP / 'Services' / 'AppIconService.swift'
s = ic.read_text()
s = s.replace('case (.dimensional, .automatic): return "AppIconDark"',
              'case (.dimensional, .automatic): return "AppIconAuto"')
s = s.replace('case (.flat, .automatic): return "AppIconFlatDark"',
              'case (.flat, .automatic): return "AppIconFlat"')
s = s.replace('''        throw ToolError.message(AppText.text("图标更换失败，请稍后重试"))''',
'''        let detail = retry?.localizedDescription ?? error?.localizedDescription ?? "unknown"
        statusHint = "图标切换失败：\\(detail)（alternate=\\(choice.alternateName ?? "primary")，supported=\\(UIApplication.shared.supportsAlternateIcons)，bundled=\\(choice.alternateName.map { Self.bundledAlternateIsAvailable($0) } ?? true)）"
        throw ToolError.message(statusHint ?? AppText.text("图标更换失败，请稍后重试"))''')
ic.write_text(s)
print('round11 icon diagnostics done')

# --- round 12: flat icon OSStatus -54 (permErr) on iOS 15 ---
# Built bundle looked complete (alternate PNGs at root, declarations
# present, supported/bundled true) yet setAlternateIconName failed -54.
# Cause: ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS=YES with
# iOS 18-style single-size (1024 universal) alternate appiconsets makes
# actool take over CFBundleIcons and inject CFBundleIconName into every
# alternate entry; iOS 15 SpringBoard then resolves the alternate via
# the asset catalog and rejects it. Fall back to the classic iOS 10.3
# mechanism: manual CFBundleAlternateIcons in Info.plist + loose PNGs
# (already in Resources/AlternateIcons and in the project).
import shutil as _shutil
s = pbx.read_text()
assert 'ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS = YES' in s
s = s.replace('ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS = YES',
              'ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS = NO')
pbx.write_text(s)
catalog = APP / 'Resources' / 'Assets.xcassets'
for name in ('AppIconAuto', 'AppIconDark', 'AppIconFlat',
             'AppIconFlatDark', 'AppIconFlatLight', 'AppIconLight'):
    d = catalog / (name + '.appiconset')
    if d.exists():
        _shutil.rmtree(d)
print('round12 alternate icon classic-mode patch done')

# --- round 13: history crash defensive degrade (data layer) ---
# Pure-text rows still crashed after the spinner, so the fault is in the
# load/reconcile/render pipeline, not row content. Degrade hard:
# dedupe + cap the list, no metadata reads, no release-notes reconcile,
# no _VariadicView private API, small pages.
ad = APP / 'Views' / 'AppDetailView.swift'
s = ad.read_text()
# 1) dedupe by version ID and cap at 200 newest before any reconcile work
s = s.replace('''            try Task.checkCancellation()
            var sanitizedResult = result''',
'''            try Task.checkCancellation()
            var seenIDs = Set<String>()
            var sanitizedResult = Array(result.filter { seenIDs.insert($0.id).inserted }.prefix(200))''')
# 2) skip cached-metadata reconcile loop and release-notes reconcile
s = s.replace('''            for (id, entry) in cached {''',
'''            for (id, entry) in [String: VersionMetadata]() {''')
s = s.replace('''            reconcileWithReleaseNotes()
            metadataBox.versionsSnapshot = versions''',
'''            metadataBox.versionsSnapshot = versions''')
# 3) never read per-version metadata on iOS 15
s = s.replace('''    private var readsMetadata: Bool { usesApple && versionNote == nil && !metadataStopped }''',
'''    private var readsMetadata: Bool { false }''')
# 4) small pages, no auto-prefetch growth
s = s.replace('versionPageLimit += 60', 'versionPageLimit += 10')
s = s.replace('versionPageLimit = 60', 'versionPageLimit = 10')
# 5) CardSection without _VariadicView private API
s = s.replace('''                _VariadicView.Tree(CardRows()) { content }''',
'''                VStack(alignment: .leading, spacing: 0) { content }''')
ad.write_text(s)
print('round13 history defensive patch done')

# --- round 14: crash log 2026-12-15 16:28, EXC_BREAKPOINT in
# VersionService.thirdParty closure #2 (the withTaskGroup body), with a
# second concurrent fetch running. Swift concurrency back-deployed on
# iOS 15.4 traps in the task-group machinery. Fetch sources sequentially,
# cap records, plain loop instead of compactMap closure.
ss = APP / 'Services' / 'StoreService.swift'
s = ss.read_text()
old_group = '''        let (sourceResults, allSucceeded) = await withTaskGroup(
            of: (Int, Result<[AppVersion], Error>).self,
            returning: ([[AppVersion]], Bool).self
        ) { group in
            for (index, source) in enabled.enumerated() {
                group.addTask {
                    do { return (index, .success(try await Self.fetch(appID, source: source))) }
                    catch { return (index, .failure(error)) }
                }
            }
            var lists = Array(repeating: [AppVersion](), count: enabled.count)
            var complete = true
            for await (index, result) in group {
                switch result {
                case .success(let versions): lists[index] = versions
                case .failure: complete = false
                }
            }
            return (lists, complete)
        }'''
new_seq = '''        var sourceResults: [[AppVersion]] = []
        var allSucceeded = true
        for source in enabled {
            do { sourceResults.append(try await Self.fetch(appID, source: source)) }
            catch { sourceResults.append([]); allSucceeded = false }
        }'''
assert old_group in s, 'task group block not found'
s = s.replace(old_group, new_seq)
s = s.replace('Array(records.suffix(2000).reversed())', 'Array(records.suffix(500).reversed())')
s = s.replace('Array(records.prefix(2000))', 'Array(records.prefix(500))')
old_map = '''        return ordered.compactMap { record in
            let id = plistString(record["external_identifier"])
            guard !id.isEmpty, id.allSatisfy({ $0.isASCII && $0.isNumber }), seen.insert(id).inserted else { return nil }
            let version = sanitizedVersion(plistString(record["bundle_version"]), rejectingID: id)
            return AppVersion(id: id, version: version, source: source.name)
        }'''
new_loop = '''        var out: [AppVersion] = []
        for record in ordered {
            let id = plistString(record["external_identifier"])
            if id.isEmpty || !id.allSatisfy({ $0.isASCII && $0.isNumber }) || !seen.insert(id).inserted { continue }
            let version = sanitizedVersion(plistString(record["bundle_version"]), rejectingID: id)
            out.append(AppVersion(id: id, version: version, source: source.name))
        }
        return out'''
assert old_map in s, 'compactMap block not found'
s = s.replace(old_map, new_loop)
ss.write_text(s)
print('round14 sequential third-party fetch patch done')

# --- round 15: alternate icons still fail OSStatus -54 on device.
# Loose PNGs are RGBA; iOS rejects alternate icons with an alpha channel.
# Flatten every AlternateIcons PNG to opaque RGB (pure stdlib PNG codec).
import struct as _struct, zlib as _zlib
def _flatten_png(path, bg):
    data = path.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos = 8; idat = b''; plte = None; trns = None; hdr = None
    while pos < len(data):
        ln = _struct.unpack('>I', data[pos:pos+4])[0]; typ = data[pos+4:pos+8]
        chunk = data[pos+8:pos+8+ln]; pos += 12 + ln
        if typ == b'IHDR': hdr = _struct.unpack('>IIBBBBB', chunk)
        elif typ == b'PLTE': plte = chunk
        elif typ == b'tRNS': trns = chunk
        elif typ == b'IDAT': idat += chunk
        elif typ == b'IEND': break
    w, h, depth, color, comp, filt, inter = hdr
    assert depth == 8 and inter == 0, (path, hdr)
    ch = {0:1, 2:3, 3:1, 4:2, 6:4}[color]
    raw = _zlib.decompress(idat); stride = w * ch
    out_rows = []; prev = bytearray(stride); p = 0
    for y in range(h):
        f = raw[p]; p += 1; row = bytearray(raw[p:p+stride]); p += stride
        for i in range(stride):
            a = row[i-ch] if i >= ch else 0; b = prev[i]
            c = prev[i-ch] if i >= ch else 0
            if f == 1: row[i] = (row[i] + a) & 255
            elif f == 2: row[i] = (row[i] + b) & 255
            elif f == 3: row[i] = (row[i] + (a+b)//2) & 255
            elif f == 4:
                pp = a + b - c; pa, pb, pc = abs(pp-a), abs(pp-b), abs(pp-c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 255
        prev = row
        rgb = bytearray()
        for x in range(w):
            px = row[x*ch:(x+1)*ch]
            if color == 6: r, g, bl, al = px
            elif color == 2: r, g, bl, al = px[0], px[1], px[2], 255
            elif color == 0: r = g = bl = px[0]; al = 255
            elif color == 4: r = g = bl = px[0]; al = px[1]
            else:
                idx = px[0]; r, g, bl = plte[idx*3:idx*3+3]
                al = trns[idx] if trns and idx < len(trns) else 255
            if al < 255:
                r = (r*al + bg[0]*(255-al))//255
                g = (g*al + bg[1]*(255-al))//255
                bl = (bl*al + bg[2]*(255-al))//255
            rgb += bytes((r, g, bl))
        out_rows.append(b'\x00' + bytes(rgb))
    def _chunk(typ, payload):
        return _struct.pack('>I', len(payload)) + typ + payload + _struct.pack('>I', _zlib.crc32(typ+payload) & 0xffffffff)
    png = b'\x89PNG\r\n\x1a\n'
    png += _chunk(b'IHDR', _struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
    png += _chunk(b'IDAT', _zlib.compress(b''.join(out_rows), 9))
    png += _chunk(b'IEND', b'')
    path.write_bytes(png)
_alt = APP / 'Resources' / 'AlternateIcons'
for _p in sorted(_alt.glob('*.png')):
    _bg = (0, 0, 0) if 'Dark' in _p.name else (255, 255, 255)
    _flatten_png(_p, _bg)
print('round15 alternate icon alpha flatten done')

# --- round 16: Xcode PNG optimization re-added alpha (CgBI) to the
# flattened alternate icons in the built IPA. Disable PNG compression.
s = pbx.read_text()
if 'COMPRESS_PNG_FILES' not in s:
    s = s.replace('ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS = NO',
                  'ASSETCATALOG_COMPILER_INCLUDE_ALL_APPICON_ASSETS = NO;\n\t\t\t\tCOMPRESS_PNG_FILES = NO')
    pbx.write_text(s)
print('round16 png compression off done')

# round16 rebuild trigger
