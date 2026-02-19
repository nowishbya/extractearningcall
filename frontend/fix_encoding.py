
import os

file_path = r"d:\00-VibeCode\earnings-call-processor\frontend\main.js"

with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
    text = f.read()

# Copy-pasted exactly from the View File output
# 1042:     vocabResultEn.textContent = `๐Ÿ‡บ๐Ÿ‡ธ ${data.explanation_en}`;
# 1043:     vocabResultTh.textContent = data.explanation_th ? `๐Ÿ‡น๐Ÿ‡ญ ${data.explanation_th}` : '';

# We will search for the context and replace the whole line to be safe
lines = text.split('\n')
new_lines = []

for line in lines:
    if "vocabResultEn.textContent =" in line and "explanation_en" in line:
        # Replace US Flag
        new_lines.append('    vocabResultEn.textContent = `\\uD83C\\uDDFA\\uD83C\\uDDF8 ${data.explanation_en}`;')
    elif "vocabResultTh.textContent =" in line and "explanation_th" in line:
        # Replace TH Flag
        new_lines.append("    vocabResultTh.textContent = data.explanation_th ? `\\uD83C\\uDDF9\\uD83C\\uDDED ${data.explanation_th}` : '';")
    else:
        new_lines.append(line)

with open(file_path, 'w', encoding='utf-8') as f:
    f.write('\n'.join(new_lines))

print("Fixed flags using line validation.")
