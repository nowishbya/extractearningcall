/**
 * Earnings Call Processor \u2014 Main JS
 * Handles step navigation, API calls, diff rendering, and PDF download.
 */

const API_BASE = '';

// State
let extractedData = null;
let cleanedText = '';

// DOM Elements
const rawInput = document.getElementById('raw-input');
const btnExtract = document.getElementById('btn-extract');
const btnBack1 = document.getElementById('btn-back-1');
const btnToExport = document.getElementById('btn-to-export');
const btnBack2 = document.getElementById('btn-back-2');
const btnDownload = document.getElementById('btn-download');
const loading = document.getElementById('loading');

const diffOriginal = document.getElementById('diff-original');
const diffCleaned = document.getElementById('diff-cleaned');
const verifyBar = document.getElementById('verification-bar');
const verifyIcon = document.getElementById('verify-icon');
const verifyTitle = document.getElementById('verify-title');
const verifySubtitle = document.getElementById('verify-subtitle');
const verifyStats = document.getElementById('verify-stats');

// Enable extract button when text is entered
rawInput.addEventListener('input', () => {
  btnExtract.disabled = rawInput.value.trim().length === 0;
});


// Step Navigation
function goToStep(step) {
  // Update sections
  document.querySelectorAll('.step-section').forEach(s => s.classList.remove('active'));
  document.getElementById(`step-${step}`).classList.add('active');

  // Update stepper
  document.querySelectorAll('.step').forEach(s => {
    const sStep = parseInt(s.dataset.step);
    s.classList.remove('active', 'completed');
    if (sStep === step) s.classList.add('active');
    else if (sStep < step) s.classList.add('completed');
  });

  // Update connectors
  const connectors = document.querySelectorAll('.step-connector');
  connectors.forEach((c, i) => {
    c.classList.toggle('active', i + 1 < step);
  });
}

// Extract Conversation
btnExtract.addEventListener('click', async () => {
  const rawText = rawInput.value.trim();
  if (!rawText) return;

  const useAI = document.getElementById('ai-extract-toggle')?.checked || false;

  showLoading(true);
  if (useAI) {
    document.querySelector('.loading-overlay .loading-text')?.
      setAttribute('data-original', 'Processing transcript...');
    const lt = document.querySelector('.loading-overlay .loading-text');
    if (lt) lt.textContent = '๐ค– AI is analyzing the transcript...';
  }

  try {
    const bodyData = { raw_text: rawText, use_ai: useAI };
    // If AI mode, try to get the API key from the translate key input
    if (useAI) {
      const keyInput = document.getElementById('gemini-key');
      if (keyInput && keyInput.value.trim()) {
        bodyData.api_key = keyInput.value.trim();
      }
    }

    const response = await fetch(`${API_BASE}/api/extract`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bodyData),
    });

    console.log("Response received. Payload size:", response.headers.get('content-length'));

    if (!response.ok) {
      const err = await response.json();
      throw new Error(err.error || 'Extraction failed');
    }

    console.time('jsonParse');
    extractedData = await response.json();
    console.timeEnd('jsonParse');

    cleanedText = extractedData.cleaned_text;

    renderDiff(extractedData);
    renderVerification(extractedData);
    goToStep(2);
  } catch (error) {
    alert(`Error: ${error.message}`);
  } finally {
    showLoading(false);
  }
});

// Render Diff View
// Render Diff View with Chunking/Virtualization
function renderDiff(data) {
  console.time('renderDiff');

  // Clear previous content
  diffOriginal.innerHTML = '';
  diffCleaned.innerHTML = '';

  const diffItems = data.diff_data;
  const cleanedLines = cleanedText.split('\n');

  // Stats
  const totalDiff = diffItems.length;
  const totalCleaned = cleanedLines.length;

  // Chunk size - 500 is a good balance
  const CHUNK_SIZE = 500;
  let diffIndex = 0;
  let cleanedIndex = 0;

  // Helper to create a diff line element (Original)
  function createDiffLine(line) {
    const div = document.createElement('div');
    div.className = `diff-line ${line.kept ? 'kept' : 'removed'}`;
    if (!line.text.trim()) div.classList.add('empty-line');

    const spanNum = document.createElement('span');
    spanNum.className = 'line-num';
    spanNum.textContent = line.line_number;

    const spanText = document.createElement('span');
    spanText.className = 'line-text';
    spanText.textContent = line.text || '\u00A0';

    div.appendChild(spanNum);
    div.appendChild(spanText);
    return div;
  }

  // Helper to create a cleaned line element (Right Side)
  function createCleanedLine(text, index) {
    const div = document.createElement('div');
    const isSpeaker = isSpeakerLine(text.trim());
    div.className = `diff-line ${isSpeaker ? 'speaker-line' : 'dialogue-line'}`;
    if (!text.trim()) div.classList.add('empty-line');

    const spanNum = document.createElement('span');
    spanNum.className = 'line-num';
    spanNum.textContent = index + 1;

    const spanText = document.createElement('span');
    spanText.className = 'line-text';
    spanText.textContent = text || '\u00A0';

    div.appendChild(spanNum);
    div.appendChild(spanText);
    return div;
  }

  function renderChunk() {
    const fragmentDiff = document.createDocumentFragment();
    const fragmentCleaned = document.createDocumentFragment();

    const diffLimit = Math.min(diffIndex + CHUNK_SIZE, totalDiff);
    const cleanedLimit = Math.min(cleanedIndex + CHUNK_SIZE, totalCleaned);

    // Process Original Chunk
    for (; diffIndex < diffLimit; diffIndex++) {
      fragmentDiff.appendChild(createDiffLine(diffItems[diffIndex]));
    }
    diffOriginal.appendChild(fragmentDiff);

    // Process Cleaned Chunk
    for (; cleanedIndex < cleanedLimit; cleanedIndex++) {
      fragmentCleaned.appendChild(createCleanedLine(cleanedLines[cleanedIndex], cleanedIndex));
    }
    diffCleaned.appendChild(fragmentCleaned);

    // Schedule next chunk if needed
    if (diffIndex < totalDiff || cleanedIndex < totalCleaned) {
      setTimeout(renderChunk, 0); // Yield to main thread
    } else {
      console.timeEnd('renderDiff');
    }
  }

  // Start rendering
  renderChunk();
}

// Check if a line looks like a speaker line
function isSpeakerLine(line) {
  if (!line) return false;
  // Match patterns like "Name, Title, Company:" or "Operator:"
  return /^[A-Z][a-zA-Z.\-' ]+(?:,\s*[A-Za-z.\-/' &]+)*\s*:/.test(line) ||
    /^(?:Operator|Moderator)\s*:/i.test(line) ||
    /^[A-Z][a-zA-Z.\-' ]+\s*(?:--|โ€“|\u2014)\s*/.test(line);
}

// Render Verification Badge
function renderVerification(data) {
  const v = data.verification;
  const s = data.stats;

  if (v.is_verbatim) {
    verifyBar.className = 'verification-bar success';
    verifyIcon.textContent = '\u2705';
    verifyTitle.textContent = `${v.match_percentage}% Verbatim Match`;
    verifySubtitle.textContent = 'Every line exists exactly in the original text \u2014 zero hallucination';
  } else {
    verifyBar.className = 'verification-bar warning';
    verifyIcon.textContent = '\u26A0\uFE0F';
    verifyTitle.textContent = `${v.match_percentage}% Match \u2014 ${v.mismatches.length} issue(s)`;
    verifySubtitle.textContent = 'Some lines may not match the original exactly';
  }

  verifyStats.innerHTML = `
    <div>${s.kept_lines} kept / ${s.removed_lines} removed</div>
    <div>${s.total_lines} total lines</div>
  `;
}

// Download PDF
btnDownload.addEventListener('click', async () => {
  const companyName = document.getElementById('company-name').value.trim() || 'Earnings Call Transcript';
  const callDate = document.getElementById('call-date').value.trim() || '';

  showLoading(true);
  loading.querySelector('p').textContent = 'Generating PDF...';

  try {
    const response = await fetch(`${API_BASE}/api/pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        cleaned_text: cleanedText,
        company_name: companyName,
        call_date: callDate,
        vocab_list: savedVocab,
      }),
    });

    if (!response.ok) {
      throw new Error('PDF generation failed');
    }

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'earnings_call_transcript.pdf';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  } catch (error) {
    alert(`Error: ${error.message}`);
  } finally {
    showLoading(false);
    loading.querySelector('p').textContent = 'Processing transcript...';
  }
});

// Navigation buttons
btnBack1.addEventListener('click', () => goToStep(1));
btnToExport.addEventListener('click', async () => {
  goToStep(3);
  await loadPreview();
});
btnBack2.addEventListener('click', () => goToStep(2));

const btnToTranslate = document.getElementById('btn-to-translate');
const btnBack3 = document.getElementById('btn-back-3');
const btnTranslate = document.getElementById('btn-translate');
const translateStatus = document.getElementById('translate-status');

btnToTranslate.addEventListener('click', () => goToStep(4));
btnBack3.addEventListener('click', () => goToStep(3));

// Translate with Gemini
btnTranslate.addEventListener('click', async () => {
  btnTranslate.disabled = true;
  translateStatus.textContent = 'Translating... this may take a minute';
  translateStatus.className = 'translate-status translating';

  try {
    const response = await fetch(`${API_BASE}/api/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cleaned_text: cleanedText }),
    });

    if (response.status === 429) {
      throw new Error('Quota exceeded. Please wait a moment.');
    }
    if (!response.ok) {
      const err = await response.json();
      throw new Error(err.error || 'Translation failed');
    }

    const data = await response.json();
    renderComparison(data.blocks);
    translateStatus.textContent = `\u2705 Translated ${data.blocks.length} speaker blocks`;
    translateStatus.className = 'translate-status success';
  } catch (error) {
    translateStatus.textContent = `\u274C ${error.message}`;
    translateStatus.className = 'translate-status error';
  } finally {
    btnTranslate.disabled = false;
  }
});

// Render side-by-side comparison
let translatedBlocks = []; // Store for audio playback

function renderComparison(blocks) {
  translatedBlocks = blocks;
  const container = document.getElementById('compare-container');
  const blocksDiv = document.getElementById('compare-blocks');
  container.style.display = 'block';
  blocksDiv.innerHTML = '';

  blocks.forEach((block, index) => {
    const row = document.createElement('div');
    row.className = 'compare-row';

    // Parse speaker name and role
    const parts = block.speaker.split(',');
    const name = parts[0].trim();
    const role = parts.slice(1).join(',').trim();

    // Build Thai HTML with hoverable sentence spans AND paragraph breaks
    let thaiHtml = '';

    if (block.pairs && block.pairs.length > 0) {
      let searchIndex = 0;
      const fullEnglish = block.english; // Original text with newlines

      thaiHtml = block.pairs.map((pair, i) => {
        const thText = escapeHtml(pair.th);
        const enText = escapeHtml(pair.en);
        let prefix = '';

        // Try to find this sentence in the original block
        // We use a simple indexOf check. If Gemini changed the text slightly, this might fail,
        // but it works for 95% of cases which is better than nothing.
        const foundIdx = fullEnglish.indexOf(pair.en, searchIndex);

        if (foundIdx !== -1) {
          const gap = fullEnglish.substring(searchIndex, foundIdx);
          // Check for paragraph breaks (double newline)
          if (gap.includes('\n\n') || (gap.match(/\n/g) || []).length >= 2) {
            prefix = '<br><br>';
          } else if (gap.includes('\n')) {
            // Single newline - treating as space or break?
            // Let's use <br> to be safe if user wants "separate"
            // But usually single newline in transcript is just line wrap.
            // We'll stick to space for single newline unless it's a list?
            // Actually, compare-col has white-space: pre-wrap.
            prefix = gap;
          }
          searchIndex = foundIdx + pair.en.length;
        } else {
          // Not found (maybe slightly different text), just add space
          prefix = ' ';
        }

        // First item doesn't need prefix unless it's meaningful
        if (i === 0) prefix = '';

        return `${prefix}<span class="thai-sentence" data-en="${enText}">${thText}</span>`;
      }).join('');

      thaiHtml += '<div class="hover-hint">\uD83D\uDCA1 Hover over Thai text to see English</div>';
    } else {
      thaiHtml = escapeHtml(block.thai);
    }

    const hasThai = block.thai && !block.thai.startsWith('[Translation');
    row.innerHTML = `
      <div class="compare-speaker">
        <span class="speaker-name">${escapeHtml(name)}</span>
        ${role ? `<span class="speaker-role">${escapeHtml(role)}</span>` : ''}
      </div>
      <div class="compare-cols">
        <div class="compare-col english">${escapeHtml(block.english)}</div>
        <div class="compare-col thai">
          <div class="thai-text">${thaiHtml}</div>
          ${hasThai ? `
            <button class="btn-play-block" data-index="${index}" title="Play audio for ${escapeHtml(name)}">
              ๐”
            </button>
          ` : ''}
        </div>
      </div>
    `;
    blocksDiv.appendChild(row);
  });

  // Attach play listeners
  blocksDiv.querySelectorAll('.btn-play-block').forEach(btn => {
    btn.addEventListener('click', () => {
      const idx = parseInt(btn.dataset.index);
      playBlockAudio(idx, btn);
    });
  });

  // Attach tooltip listeners for hoverable Thai sentences
  initThaiTooltips();
}

// Floating tooltip for Thai-to-English hover
function initThaiTooltips() {
  // Create tooltip element if not exists
  let tooltip = document.getElementById('thai-tooltip');
  if (!tooltip) {
    tooltip = document.createElement('div');
    tooltip.id = 'thai-tooltip';
    tooltip.className = 'thai-tooltip';
    document.body.appendChild(tooltip);
  }

  document.querySelectorAll('.thai-sentence').forEach(span => {
    span.addEventListener('mouseenter', (e) => {
      const en = span.getAttribute('data-en');
      if (!en) return;
      tooltip.textContent = en;
      tooltip.classList.add('visible');
      positionTooltip(e, tooltip);
    });

    span.addEventListener('mousemove', (e) => {
      positionTooltip(e, tooltip);
    });

    span.addEventListener('mouseleave', () => {
      tooltip.classList.remove('visible');
    });
  });
}

function positionTooltip(e, tooltip) {
  const x = e.clientX;
  const y = e.clientY;
  const pad = 12;
  // Position above the cursor
  tooltip.style.left = `${x + pad}px`;
  tooltip.style.top = `${y - tooltip.offsetHeight - pad}px`;
  // If goes off-screen top, show below
  if (y - tooltip.offsetHeight - pad < 10) {
    tooltip.style.top = `${y + pad}px`;
  }
}

// Play audio for a single block
async function playBlockAudio(index, btn) {
  const block = translatedBlocks[index];
  if (!block || !block.thai) return;

  const originalText = btn.textContent;
  btn.textContent = '\u231B';
  btn.disabled = true;

  try {
    const response = await fetch(`${API_BASE}/api/tts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ thai_text: block.thai, speaker: block.speaker }),
    });

    if (!response.ok) throw new Error('TTS failed');

    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const player = document.getElementById('audio-player');
    player.src = url;
    player.style.display = 'none';

    btn.textContent = '\u23F9';
    player.play();

    player.onended = () => {
      btn.textContent = '\uD83D\uDD0A';
      btn.disabled = false;
      URL.revokeObjectURL(url);
    };
  } catch (error) {
    btn.textContent = '\uD83D\uDD0A';
    btn.textContent = '\u274C';
  }
}

// Play All - sequential playback of all blocks
const btnPlayAll = document.getElementById('btn-play-all');
let isPlayingAll = false;

btnPlayAll.addEventListener('click', async () => {
  if (isPlayingAll) {
    isPlayingAll = false;
    btnPlayAll.textContent = '\uD83D\uDD0A Play All';
    document.getElementById('audio-player').pause();
    return;
  }

  isPlayingAll = true;
  btnPlayAll.textContent = '\u23F9 Stop';

  for (let i = 0; i < translatedBlocks.length; i++) {
    if (!isPlayingAll) break;
    const block = translatedBlocks[i];
    if (!block.thai || block.thai.startsWith('[Translation')) continue;

    // Highlight current row
    const rows = document.querySelectorAll('.compare-row');
    rows.forEach(r => r.classList.remove('playing'));
    if (rows[i]) rows[i].classList.add('playing');

    try {
      const response = await fetch(`${API_BASE}/api/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ thai_text: block.thai, speaker: block.speaker }),
      });

      if (!response.ok) continue;

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const player = document.getElementById('audio-player');
      player.src = url;
      player.play();

      await new Promise(resolve => {
        player.onended = () => {
          URL.revokeObjectURL(url);
          resolve();
        };
      });
    } catch (e) { continue; }
  }

  isPlayingAll = false;
  btnPlayAll.textContent = '\uD83D\uDD0A Play All';
  document.querySelectorAll('.compare-row').forEach(r => r.classList.remove('playing'));
});

// Load transcript preview
async function loadPreview() {
  const previewContainer = document.getElementById('preview-container');
  previewContainer.innerHTML = '<div class="preview-loading">Loading preview...</div>';

  try {
    const response = await fetch(`${API_BASE}/api/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cleaned_text: cleanedText }),
    });

    if (!response.ok) throw new Error('Preview failed');

    const data = await response.json();
    previewContainer.innerHTML = data.html;
  } catch (error) {
    previewContainer.innerHTML = '<div class="preview-loading">Preview unavailable</div>';
  }
}

// Helpers
// --- Transcript Storage (NotebookLM-style) ---

let currentTranscriptId = null;
const transcriptListEl = document.getElementById('transcript-list');
const btnNewTranscript = document.getElementById('btn-new-transcript');

// Debounce helper
function debounce(func, wait) {
  let timeout;
  return function executedFunction(...args) {
    const later = () => {
      clearTimeout(timeout);
      func(...args);
    };
    clearTimeout(timeout);
    timeout = setTimeout(later, wait);
  };
}

// Load sidebar list
async function loadTranscriptList() {
  try {
    const response = await fetch(`${API_BASE}/api/transcripts`);
    if (!response.ok) return;
    const list = await response.json();

    transcriptListEl.innerHTML = '';

    if (list.length === 0) {
      transcriptListEl.innerHTML = '<div class="transcript-list-loading">No transcripts yet</div>';
      return;
    }

    list.forEach(item => {
      const el = document.createElement('div');
      el.className = `transcript-item ${item.id === currentTranscriptId ? 'active' : ''}`;
      el.innerHTML = `
        <div class="transcript-info">
          <div class="transcript-title">${escapeHtml(item.title || 'Untitled')}</div>
          <div class="transcript-date">${new Date(item.date).toLocaleDateString()}</div>
        </div>
        <button class="transcript-delete" title="Delete" data-id="${item.id}">\u00D7</button>
      `;

      // Click to load
      el.addEventListener('click', (e) => {
        if (!e.target.classList.contains('transcript-delete')) {
          loadTranscript(item.id);
        }
      });

      // Delete
      el.querySelector('.transcript-delete').addEventListener('click', async (e) => {
        e.stopPropagation();
        if (confirm('Delete this transcript?')) {
          await fetch(`${API_BASE}/api/transcripts/${item.id}`, { method: 'DELETE' });
          if (item.id === currentTranscriptId) {
            // If deleted current, clear screen
            window.clearAndReload(false); // false = don't reload page, just reset
          } else {
            loadTranscriptList();
          }
        }
      });

      transcriptListEl.appendChild(el);
    });
  } catch (e) {
    console.error("Failed to load list", e);
  }
}

// Save to backend
async function saveTranscript() {
  const titleInput = document.getElementById('company-name');
  const dateInput = document.getElementById('call-date');
  const title = titleInput?.value.trim() || 'Untitled Transcript';

  const data = {
    id: currentTranscriptId,
    title: title,
    raw_text: rawInput.value,
    cleaned_text: cleanedText,
    vocab_list: savedVocab,
    translated_blocks: translatedBlocks,
    current_step: currentStep,
    qa_summary: currentQASummary,
    // Add other metadata if needed
  };

  try {
    const response = await fetch(`${API_BASE}/api/transcripts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });

    if (response.ok) {
      const res = await response.json();
      currentTranscriptId = res.id;
      loadTranscriptList(); // Update sidebar (titles/dates)
      // Could show a small "Saved" toast
    }
  } catch (e) {
    console.error("Save failed", e);
  }
}

const debouncedSave = debounce(saveTranscript, 2000); // Auto-save after 2s inactivity

// Load specific transcript
async function loadTranscript(id) {
  try {
    showLoading(true);
    loading.querySelector('p').textContent = 'Loading transcript...';

    const response = await fetch(`${API_BASE}/api/transcripts/${id}`);
    if (!response.ok) throw new Error("Load failed");

    const data = await response.json();
    currentTranscriptId = data.id;

    // Restore state
    rawInput.value = data.raw_text || '';
    cleanedText = data.cleaned_text || '';
    savedVocab = data.vocab_list || [];
    translatedBlocks = data.translated_blocks || [];
    currentStep = data.current_step || 1;

    // Restore UI
    if (data.title) {
      const titleInput = document.getElementById('company-name');
      if (titleInput) titleInput.value = data.title;
    }

    // Extracted Data restoration
    if (cleanedText) {
      btnExtract.disabled = false; // Input is populated
      // We might not have 'extractedData' (the diff) stored in backend model currently
      // But we have clean text. We can reconstruct or just show clean text.
      // For now, let's just make sure UI respects step.

      // Re-render things
      if (currentStep >= 2) {
        diffCleaned.innerHTML = '';
        // Simple render if diff data missing (we didn't store diff_data in backend model for simplicity)
        // We can just render cleaned text lines
        cleanedText.split('\n').forEach(line => {
          const div = document.createElement('div');
          div.className = isSpeakerLine(line) ? 'diff-line speaker-line' : 'diff-line dialogue-line';
          div.innerHTML = `<span class="line-text">${escapeHtml(line)}</span>`;
          diffCleaned.appendChild(div);
        });
      }

      if (currentStep >= 4 && translatedBlocks.length) {
        renderComparison(translatedBlocks);
        translateStatus.className = 'translate-status success';
        translateStatus.textContent = `\u2705 Restored translations`;
      }
    }

    if (state.translatedBlocks && state.translatedBlocks.length > 0) {
      renderComparison(state.translatedBlocks);
      translateStatus.textContent = `\u2705 Restored ${state.translatedBlocks.length} translated blocks from save`;
      translateStatus.className = 'translate-status success';
    }

    if (data.qa_summary) {
      currentQASummary = data.qa_summary;
      currentQASummaryText = cleanedText;
    } else {
      currentQASummary = null;
      currentQASummaryText = null;
    }

    renderSavedVocab();
    goToStep(currentStep);

    // Update sidebar active state
    loadTranscriptList();

  } catch (e) {
    console.error(e);
    alert('Failed to load transcript');
  } finally {
    showLoading(false);
  }
}

// Hook up events
btnNewTranscript.addEventListener('click', () => {
  if (confirm('Create new transcript? Unsaved changes to current one might be lost.')) {
    window.clearAndReload(false);
  }
});

// Initial load
loadTranscriptList();


// --- Q&A Explainer (ELI18) ---

const btnExplainQA = document.getElementById('btn-explain-qa');
const qaContainer = document.getElementById('qa-container');
const btnCloseQA = document.getElementById('btn-close-qa');
const qaResult = document.getElementById('qa-result');
const qaLoading = document.getElementById('qa-loading');
const qaError = document.getElementById('qa-error');

if (btnExplainQA) {
  btnExplainQA.addEventListener('click', async () => {
    if (!cleanedText) {
      alert('Please extract conversation first.');
      return;
    }

    // Show container
    qaContainer.style.display = 'block';

    // Check if we already have a cached summary for this text
    if (currentQASummary && currentQASummaryText === cleanedText) {
      qaResult.innerHTML = currentQASummary;
      qaResult.style.display = 'block';
      qaLoading.style.display = 'none';
      qaError.style.display = 'none';
      qaContainer.scrollIntoView({ behavior: 'smooth' });
      return;
    }

    qaLoading.style.display = 'flex';
    qaResult.style.display = 'none';
    qaError.style.display = 'none';

    // Scroll to it
    qaContainer.scrollIntoView({ behavior: 'smooth' });

    try {
      const bodyData = { transcript_text: cleanedText };
      const keyInput = document.getElementById('gemini-key');
      if (keyInput && keyInput.value.trim()) {
        bodyData.api_key = keyInput.value.trim();
      }

      const response = await fetch(`${API_BASE}/api/explain-qa`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyData),
      });

      if (response.status === 429) {
        throw new Error('Quota exceeded. Please wait a moment.');
      }

      if (!response.ok) {
        const err = await response.json();
        throw new Error(err.error || 'Q&A Explanation failed');
      }

      const data = await response.json();

      // Render Markdown (simple)
      // We can use a library like marked, but for now simple replacement or just text
      // Ideally we should have imported 'marked' or similar. 
      // Let's do basic formatting: **bold** -> <strong>, \n -> <br>
      let html = escapeHtml(data.summary)
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\n/g, '<br>');

      // Cache it
      currentQASummary = html;
      currentQASummaryText = cleanedText;
      saveState(); // Persist to local storage

      qaResult.innerHTML = html;
      qaResult.style.display = 'block';

    } catch (e) {
      qaError.textContent = `\u274C ${e.message}`;
      qaError.style.display = 'block';
    } finally {
      qaLoading.style.display = 'none';
    }
  });
}

if (btnCloseQA) {
  btnCloseQA.addEventListener('click', () => {
    qaContainer.style.display = 'none';
  });
}

// --- End Storage ---

function showLoading(show) {
  loading.classList.toggle('active', show);
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = text;
  return div.innerHTML;
}

// State Persistence
let currentStep = 1;
let currentQASummary = null;
let currentQASummaryText = null;

function saveState() {
  const state = {
    step: currentStep,
    rawText: rawInput.value,
    extractedData: extractedData,
    cleanedText: cleanedText,
    translatedBlocks: translatedBlocks,
    qaSummary: currentQASummary,
    qaSummaryText: currentQASummaryText,
    timestamp: new Date().toISOString()
  };
  localStorage.setItem('earningsCallState', JSON.stringify(state));
}

function loadState() {
  const saved = localStorage.getItem('earningsCallState');
  if (!saved) return;

  try {
    const state = JSON.parse(saved);

    // Restore inputs and data
    if (state.rawText) {
      rawInput.value = state.rawText;
      btnExtract.disabled = false;
    }

    if (state.extractedData) {
      extractedData = state.extractedData;
      cleanedText = state.cleanedText || '';
      renderDiff(extractedData);
      renderVerification(extractedData);
    }

    if (state.translatedBlocks && state.translatedBlocks.length > 0) {
      renderComparison(state.translatedBlocks);
      translateStatus.textContent = `\u2705 Restored ${state.translatedBlocks.length} translated blocks from save`;
      translateStatus.className = 'translate-status success';
    }

    if (state.qaSummary) {
      currentQASummary = state.qaSummary;
      currentQASummaryText = state.qaSummaryText;
    }

    // Restore step
    if (state.step && state.step > 1) {
      goToStep(state.step);
    }
  } catch (e) {
    console.error("Failed to load state", e);
  }
}

// Clear state and reload (for New button)
// Clear state and reload (for New button)
window.clearAndReload = function (reload = true) {
  localStorage.removeItem('earningsCallState');
  currentTranscriptId = null;
  if (reload) {
    location.reload();
  } else {
    // Reset variables
    rawInput.value = '';
    cleanedText = '';
    extractedData = null;
    savedVocab = [];
    savedVocab = [];
    translatedBlocks = [];
    currentStep = 1;
    currentTranscriptId = null;
    currentQASummary = null;
    currentQASummaryText = null;
    const titleInput = document.getElementById('company-name');
    if (titleInput) titleInput.value = '';

    renderSavedVocab();
    goToStep(1);
    diffOriginal.innerHTML = '';
    diffCleaned.innerHTML = '';
    if (typeof compareBlocks !== 'undefined') compareBlocks.innerHTML = '';
    if (typeof translateStatus !== 'undefined') translateStatus.textContent = '';

    // Update URL?
    loadTranscriptList();
  }
};

// Auto-load on startup
document.addEventListener('DOMContentLoaded', loadState);

// --- Hook into existing functions ---

// Override goToStep to save state
// Override goToStep to save state
const originalGoToStep = goToStep;
goToStep = function (step) {
  currentStep = step;
  originalGoToStep(step);
  saveState();
  if (typeof debouncedSave === 'function') debouncedSave();
};

// Hook into Save State to also auto-save to backend
// We need to redefine saveState slightly if we want to hook it cleanly, but direct injection here is easiest
const originalSaveStateFunc = saveState;
saveState = function () {
  originalSaveStateFunc();
  if (typeof debouncedSave === 'function') debouncedSave();
};

// Hook into Extract data success to save state
const originalExtractListener = btnExtract.onclick;
// Note: We can't easily hook addeventlistener this way effectively without refactoring.
// Instead, I'll append the saveState call to the existing listeners by modifying the file content directly in the next steps 
// if I wasn't using replacement. But since I am replacing, I should have just modified the functions.

// Since I am at the end of the file, I will just add listeners that update state when data changes 
// OR I rely on goToStep saving the state, which happens after extraction and during navigation.
// However, translation happens *without* leaving step 4 sometimes.

// Let's hook translation success
const originalRenderComparison = renderComparison;
renderComparison = function (blocks) {
  originalRenderComparison(blocks);
  saveState();
};

// Hook renderDiff to save extraction result
const originalRenderDiff = renderDiff;
renderDiff = function (data) {
  originalRenderDiff(data);
  saveState();
};

// --- New Shortcuts ---
// Shortcut straight to translate
const btnShortcut = document.getElementById('btn-to-translate-shortcut');
if (btnShortcut) {
  btnShortcut.addEventListener('click', () => {
    // If extracted data exists, go to step 4
    if (extractedData) {
      goToStep(4);
    } else {
      alert('Please extract conversation first.');
    }
  });
}

// Make steps clickable
document.querySelectorAll('.step').forEach(s => {
  s.style.cursor = 'pointer';
  s.addEventListener('click', () => {
    const step = parseInt(s.dataset.step);
    // Only allow navigation to 1 (always) or others (if data exists)
    if (extractedData || step === 1) {
      goToStep(step);
    }
  });
});


// --- Vocab Explainer Panel ---

// Saved vocab in localStorage
let savedVocab = JSON.parse(localStorage.getItem('earnings_vocab') || '[]');

// DOM handles
const vocabToggleBtn = document.getElementById('vocab-toggle-btn');
const vocabPanel = document.getElementById('vocab-panel');
const vocabPanelClose = document.getElementById('vocab-panel-close');
const vocabInput = document.getElementById('vocab-input');
const vocabExplainBtn = document.getElementById('vocab-explain-btn');
const vocabResult = document.getElementById('vocab-result');
const vocabResultTerm = document.getElementById('vocab-result-term');
const vocabResultLoading = document.getElementById('vocab-result-loading');
const vocabResultContent = document.getElementById('vocab-result-content');
const vocabResultEn = document.getElementById('vocab-result-en');
const vocabResultTh = document.getElementById('vocab-result-th');
const vocabResultError = document.getElementById('vocab-result-error');
const vocabSaveBtn = document.getElementById('vocab-save-btn');
const vocabSavedList = document.getElementById('vocab-saved-list');
const vocabSavedCount = document.getElementById('vocab-saved-count');

// Current explanation data (for saving)
let currentVocabData = null;

// Toggle panel
vocabToggleBtn.addEventListener('click', () => {
  vocabPanel.classList.toggle('open');
  vocabToggleBtn.classList.toggle('active');
  if (vocabPanel.classList.contains('open')) {
    vocabInput.focus();
  }
});

vocabPanelClose.addEventListener('click', () => {
  vocabPanel.classList.remove('open');
  vocabToggleBtn.classList.remove('active');
});

// Enable explain button when input has text
// Enable explain button when input has text & clear result if empty
vocabInput.addEventListener('input', () => {
  const term = vocabInput.value.trim();
  vocabExplainBtn.disabled = !term;
  if (!term) {
    vocabResult.style.display = 'none';
    currentVocabData = null;
  }
});

// Enter to explain
vocabInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && vocabInput.value.trim()) {
    explainTerm(vocabInput.value.trim());
  }
});

vocabExplainBtn.addEventListener('click', () => {
  if (vocabInput.value.trim()) {
    explainTerm(vocabInput.value.trim());
  }
});

async function explainTerm(term) {
  currentVocabData = null;
  vocabResult.style.display = 'block';
  vocabResultTerm.textContent = term;
  vocabResultLoading.style.display = 'block';
  vocabResultContent.style.display = 'none';
  vocabResultError.style.display = 'none';
  vocabSaveBtn.style.display = 'none';
  vocabSaveBtn.textContent = '\uD83D\uDCBE Save to My Vocab';
  vocabSaveBtn.disabled = false;
  vocabExplainBtn.disabled = true;

  try {
    const bodyData = { term: term, context: cleanedText ? cleanedText.substring(0, 500) : '' };
    const keyInput = document.getElementById('gemini-key');
    if (keyInput && keyInput.value.trim()) {
      bodyData.api_key = keyInput.value.trim();
    }

    const response = await fetch(`${API_BASE}/api/explain`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bodyData),
    });

    if (response.status === 429) {
      throw new Error('Quota exceeded. Please wait a moment.');
    }

    if (!response.ok) {
      const err = await response.json();
      throw new Error(err.error || 'Explanation failed');
    }

    const data = await response.json();
    vocabResultLoading.style.display = 'none';
    vocabResultContent.style.display = 'block';
    vocabResultEn.textContent = `\uD83C\uDDFA\uD83C\uDDF8 ${data.explanation_en}`;
    vocabResultTh.textContent = data.explanation_th ? `\uD83C\uDDF9\uD83C\uDDED ${data.explanation_th}` : '';

    // Show save button if not already saved
    currentVocabData = { term, en: data.explanation_en, th: data.explanation_th || '' };
    const alreadySaved = savedVocab.some(v => v.term.toLowerCase() === term.toLowerCase());
    vocabSaveBtn.style.display = alreadySaved ? 'none' : 'block';
    if (alreadySaved) {
      vocabSaveBtn.style.display = 'block';
      vocabSaveBtn.textContent = '\u2705 Already Saved';
      vocabSaveBtn.disabled = true;
    }
  } catch (err) {
    vocabResultLoading.style.display = 'none';
    vocabResultError.style.display = 'block';
    vocabResultError.textContent = `\u274C ${err.message}`;
  } finally {
    vocabExplainBtn.disabled = !vocabInput.value.trim();
  }
}

// Save vocab
vocabSaveBtn.addEventListener('click', () => {
  if (!currentVocabData) return;
  const alreadySaved = savedVocab.some(v => v.term.toLowerCase() === currentVocabData.term.toLowerCase());
  if (alreadySaved) return;

  savedVocab.unshift({
    term: currentVocabData.term,
    en: currentVocabData.en,
    th: currentVocabData.th,
    savedAt: new Date().toISOString(),
  });
  localStorage.setItem('earnings_vocab', JSON.stringify(savedVocab));
  vocabSaveBtn.textContent = '\u2705 Saved!';
  vocabSaveBtn.disabled = true;
  renderSavedVocab();
});

// Render saved vocab list
function renderSavedVocab() {
  vocabSavedCount.textContent = savedVocab.length;

  if (savedVocab.length === 0) {
    vocabSavedList.innerHTML = '<div class="vocab-saved-empty">No saved words yet. Explain a term and click \uD83D\uDCBE Save.</div>';
    return;
  }

  vocabSavedList.innerHTML = savedVocab.map((v, i) => `
    <div class="vocab-saved-item">
      <div class="vocab-saved-item-header">
        <div class="vocab-saved-item-content">
          <span class="vocab-saved-chevron">\u25B6</span>
          <strong class="vocab-saved-term">${escapeHtml(v.term)}</strong>
        </div>
        <button class="vocab-delete-btn" data-index="${i}" title="Remove">\uD83D\uDDD1\uFE0F</button>
      </div>
      <div class="vocab-saved-body">
        <div class="vocab-saved-en">${escapeHtml(v.en)}</div>
        ${v.th ? `<div class="vocab-saved-th">${escapeHtml(v.th)}</div>` : ''}
      </div>
    </div>
  `).join('');

  // Expand/Collapse handlers
  vocabSavedList.querySelectorAll('.vocab-saved-item-header').forEach(header => {
    header.addEventListener('click', (e) => {
      if (e.target.closest('.vocab-delete-btn')) return; // Ignore delete clicks
      header.closest('.vocab-saved-item').classList.toggle('expanded');
    });
  });

  // Delete handlers
  vocabSavedList.querySelectorAll('.vocab-delete-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation(); // Prevent expansion
      const idx = parseInt(btn.dataset.index);
      savedVocab.splice(idx, 1);
      localStorage.setItem('earnings_vocab', JSON.stringify(savedVocab));
      renderSavedVocab();
    });
  });
}

// Also support double-click as shortcut (opens panel + explains the word)
document.addEventListener('dblclick', (e) => {
  const target = e.target;
  const isInTranscript = target.closest('.compare-col') ||
    target.closest('.diff-content') ||
    target.closest('.preview-container');
  if (!isInTranscript) return;

  const canvas = document.getElementById('draw-canvas');
  if (canvas && canvas.style.pointerEvents === 'auto') return;

  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0) return;
  const word = selection.toString().trim();
  if (!word || word.length > 60 || word.includes('\n')) return;

  // Open panel and explain
  vocabPanel.classList.add('open');
  vocabToggleBtn.classList.add('active');
  vocabInput.value = word;
  explainTerm(word);
});

// Init saved vocab on load
// Defer heavy init to unblock main thread
setTimeout(() => {
  requestAnimationFrame(() => {
    try {
      renderSavedVocab();
    } catch (e) {
      console.error("Error rendering saved vocab:", e);
      // Failsafe: corrupt data clearing
      if (confirm("Saved vocabulary data seems corrupted and causing issues. Clear it?")) {
        localStorage.removeItem('earnings_vocab');
        location.reload();
      }
    }
  });
}, 100);


// --- Drawing / Highlight Tool ---

let drawMode = null; // 'pen' | 'highlighter' | 'eraser' | null
let isDrawing = false;
let drawCanvas = null;
let drawCtx = null;

function initDrawCanvas() {
  if (drawCanvas) return;

  drawCanvas = document.getElementById('draw-canvas');
  if (!drawCanvas) return;
  drawCtx = drawCanvas.getContext('2d');

  function resizeCanvas() {
    const dpr = window.devicePixelRatio || 1;
    drawCanvas.width = window.innerWidth * dpr;
    drawCanvas.height = window.innerHeight * dpr;
    drawCanvas.style.width = window.innerWidth + 'px';
    drawCanvas.style.height = window.innerHeight + 'px';
    drawCtx.scale(dpr, dpr);
  }

  resizeCanvas();
  window.addEventListener('resize', resizeCanvas);

  drawCanvas.addEventListener('mousedown', (e) => {
    if (!drawMode) return;
    isDrawing = true;
    drawCtx.beginPath();
    drawCtx.moveTo(e.clientX, e.clientY);
  });

  drawCanvas.addEventListener('mousemove', (e) => {
    if (!isDrawing || !drawMode) return;

    if (drawMode === 'pen') {
      drawCtx.globalCompositeOperation = 'source-over';
      drawCtx.strokeStyle = '#3b82f6';
      drawCtx.lineWidth = 2;
      drawCtx.lineCap = 'round';
      drawCtx.lineJoin = 'round';
    } else if (drawMode === 'highlighter') {
      drawCtx.globalCompositeOperation = 'source-over';
      drawCtx.strokeStyle = 'rgba(234, 179, 8, 0.35)';
      drawCtx.lineWidth = 20;
      drawCtx.lineCap = 'round';
      drawCtx.lineJoin = 'round';
    } else if (drawMode === 'eraser') {
      drawCtx.globalCompositeOperation = 'destination-out';
      drawCtx.lineWidth = 30;
      drawCtx.lineCap = 'round';
      drawCtx.lineJoin = 'round';
    }

    drawCtx.lineTo(e.clientX, e.clientY);
    drawCtx.stroke();
    drawCtx.beginPath();
    drawCtx.moveTo(e.clientX, e.clientY);
  });

  drawCanvas.addEventListener('mouseup', () => { isDrawing = false; });
  drawCanvas.addEventListener('mouseleave', () => { isDrawing = false; });
}

function setDrawMode(mode) {
  if (!drawCanvas) initDrawCanvas();
  if (!drawCanvas) return;

  const toolbar = document.getElementById('draw-toolbar');

  if (drawMode === mode) {
    // Toggle off
    drawMode = null;
    drawCanvas.style.pointerEvents = 'none';
    drawCanvas.classList.remove('active');
    toolbar.querySelectorAll('.draw-btn').forEach(b => b.classList.remove('active'));
    document.body.style.cursor = '';
    return;
  }

  drawMode = mode;
  drawCanvas.style.pointerEvents = 'auto';
  drawCanvas.classList.add('active');

  toolbar.querySelectorAll('.draw-btn').forEach(b => b.classList.remove('active'));
  const activeBtn = toolbar.querySelector(`[data-mode="${mode}"]`);
  if (activeBtn) activeBtn.classList.add('active');

  if (mode === 'pen') document.body.style.cursor = 'crosshair';
  else if (mode === 'highlighter') document.body.style.cursor = 'crosshair';
  else if (mode === 'eraser') document.body.style.cursor = 'cell';
}

function clearCanvas() {
  if (!drawCtx || !drawCanvas) return;
  const dpr = window.devicePixelRatio || 1;
  drawCtx.clearRect(0, 0, drawCanvas.width / dpr, drawCanvas.height / dpr);
}

// Attach toolbar button listeners
document.addEventListener('DOMContentLoaded', () => {
  const toolbar = document.getElementById('draw-toolbar');
  if (!toolbar) return;

  toolbar.querySelector('[data-mode="pen"]')?.addEventListener('click', () => setDrawMode('pen'));
  toolbar.querySelector('[data-mode="highlighter"]')?.addEventListener('click', () => setDrawMode('highlighter'));
  toolbar.querySelector('[data-mode="eraser"]')?.addEventListener('click', () => setDrawMode('eraser'));
  toolbar.querySelector('[data-action="clear"]')?.addEventListener('click', clearCanvas);

  initDrawCanvas();
});

// Cancel drawing with Esc
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && drawMode) {
    setDrawMode(null);
  }
});


// --- Text Selection Highlight Tool ---

const highlightPopover = document.getElementById('highlight-popover');
const btnTextHighlight = document.getElementById('btn-text-highlight');

if (highlightPopover && btnTextHighlight) {
  document.addEventListener('selectionchange', () => {
    // 1. Validate selection
    const selection = window.getSelection();
    if (!selection || selection.rangeCount === 0 || selection.isCollapsed) {
      highlightPopover.classList.remove('visible');
      return;
    }

    const range = selection.getRangeAt(0);
    const text = selection.toString().trim();
    if (!text) {
      highlightPopover.classList.remove('visible');
      return;
    }

    // 2. Check if inside transcript
    // We allow highlighting in diff-content, preview-container, or comparisons
    const container = range.commonAncestorContainer.parentElement;
    const isValidContext = container.closest('.diff-content') ||
      container.closest('.compare-col') ||
      container.closest('.preview-container');

    if (!isValidContext) {
      highlightPopover.classList.remove('visible');
      return;
    }

    // 3. Position Popover
    const rect = range.getBoundingClientRect();
    // Show above the selection
    const top = rect.top + window.scrollY - 40;
    const left = rect.left + window.scrollX + (rect.width / 2) - (highlightPopover.offsetWidth / 2);

    highlightPopover.style.top = `${top}px`;
    highlightPopover.style.left = `${left}px`;
    highlightPopover.classList.add('visible');
  });

  btnTextHighlight.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();

    const selection = window.getSelection();
    if (!selection || selection.rangeCount === 0) return;

    const range = selection.getRangeAt(0);

    // Create highlight element
    try {
      const mark = document.createElement('mark');
      mark.className = 'highlight-text';
      range.surroundContents(mark);

      // Clear selection
      selection.removeAllRanges();
      highlightPopover.classList.remove('visible');

    } catch (err) {
      console.warn('Highlight failed (likely crosses block boundaries):', err);
      alert('Cannot highlight across paragraphs. Please select within a paragraph.');
    }
  });

  // Hide popover on scroll to prevent misalignment
  window.addEventListener('scroll', () => {
    if (highlightPopover.classList.contains('visible')) {
      highlightPopover.classList.remove('visible');
    }
  }, { passive: true });
}



