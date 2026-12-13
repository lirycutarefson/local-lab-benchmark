#!/usr/bin/env bash
set -euo pipefail
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
app_dir="${LOCAL_LAB_APP_DIR:-/opt/ia/local-lab-benchmark}"
if [[ -n "${LOCAL_LAB_DATA_DIR:-}" ]]; then
    data_dir="$LOCAL_LAB_DATA_DIR"
elif [[ -f /data/IA/bench/glassnux/history.sqlite3 ]]; then
    data_dir=/data/IA/bench/glassnux
else
    data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/local-lab-benchmark"
fi
if [[ "$EUID" -eq 0 ]]; then
    echo 'Lance ce script avec ton utilisateur habituel : il demandera sudo si nécessaire.' >&2
    exit 1
fi
command -v python3 >/dev/null
python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10 minimum requis"'
if [[ -e "$data_dir/application.lock" ]] && command -v fuser >/dev/null && fuser "$data_dir/application.lock" >/dev/null 2>&1; then
    echo 'Ferme Local Lab Benchmark avant de mettre les fichiers à jour.' >&2
    exit 1
fi
echo "Installation : $app_dir"
echo "Résultats : $data_dir"
sudo install -d -m 755 "$app_dir" "$app_dir/web" "$app_dir/tests"
sudo install -d -m 755 -o "$(id -u)" -g "$(id -g)" "$data_dir"
for file in bench.py portable.py protocol.py suite.py quality.py external_quality.py local_judge.py validators.py system_info.py i18n.py reporting.py scenario_languages.py text_suite.py analysis_english.py translations.tsv README.md README.fr.md CHANGELOG.md LICENSE; do
    sudo install -m 644 "$source_dir/$file" "$app_dir/$file"
done
sudo install -m 644 "$source_dir/web/index.html" "$source_dir/web/app.js" "$source_dir/web/style.css" "$app_dir/web/"
sudo install -m 644 "$source_dir/tests/test_bench.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_quality.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_external_quality.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_local_judge.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_protocol170.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_protocol180.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_agent181.py" "$app_dir/tests/"
sudo install -m 644 "$source_dir/tests/test_ui.cjs" "$app_dir/tests/"
launcher="$(mktemp)"
trap 'rm -f -- "$launcher"' EXIT
python3 - "$app_dir" "$data_dir" > "$launcher" <<'PY'
import shlex,sys
app,data=sys.argv[1:]
print('#!/usr/bin/env bash\nset -euo pipefail')
print('exec python3 '+shlex.quote(app+'/bench.py')+' --data-dir '+shlex.quote(data)+' "$@"')
PY
sudo install -m 755 "$launcher" /usr/local/bin/local-lab-benchmark
python3 "$app_dir/bench.py" --data-dir "$data_dir" --check
echo
echo 'Installation terminée. Lancement : local-lab-benchmark --open'
