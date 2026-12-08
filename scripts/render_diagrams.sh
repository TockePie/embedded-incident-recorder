#!/usr/bin/env bash
# Збирає PNG з джерел docs/statecharts/src.
# Потрібні: mmdc (Mermaid CLI) для *.mmd і dot (Graphviz) для *.dot.
# Якщо mmdc не знаходить браузер:
#   PUPPETEER_CONFIG=/шлях/до/puppeteer.json ./scripts/render_diagrams.sh
set -euo pipefail
cd "$(dirname "$0")/../docs/statecharts"
mkdir -p img
P=()
[ -n "${PUPPETEER_CONFIG:-}" ] && P=(-p "$PUPPETEER_CONFIG")
for f in src/*.mmd; do
  n=$(basename "$f" .mmd)
  mmdc -q -i "$f" -o "img/$n.png" -c src/mermaid-config.json -b white -s 2 "${P[@]}"
done
for f in src/*.dot; do
  n=$(basename "$f" .dot)
  dot -Tpng -Gdpi=130 "$f" -o "img/$n.png"
done
echo "Готово: $(ls img | wc -l) зображень у docs/statecharts/img"
