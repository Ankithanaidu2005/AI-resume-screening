// App State
let allCandidates = [];
let activeFilter = 'all';
let currentJdSkills = [];
let countsMap = { total: 0, strong: 0, moderate: 0, low: 0 };

// Initialize on DOM load
document.addEventListener('DOMContentLoaded', () => {
    fetchConfig();
    loadActiveJD();
    setupDragAndDrop();
    fetchResumesList();
});

// Fetch system & API config
async function fetchConfig() {
    try {
        const res = await fetch('/api/config');
        const data = await res.json();
        if (data.has_llm_key) {
            document.getElementById('stat-model').innerText = 'Gemini 3.6 Flash';
        } else {
            document.getElementById('stat-model').innerText = 'TF-IDF Similarity';
            document.getElementById('chk-use-llm').checked = false;
        }
    } catch (e) {
        console.error('Failed to load config:', e);
    }
}

// Load Job Description text
async function loadActiveJD() {
    try {
        const res = await fetch('/api/jd');
        const data = await res.json();
        document.getElementById('jd-editor').value = data.text || '';
        if (data.extracted_skills) {
            renderJDSkillsTags(data.extracted_skills);
        }
    } catch (e) {
        console.error('Failed to load JD:', e);
    }
}

// Handle Preset & Custom JD Selection
async function handlePresetChange() {
    const selector = document.getElementById('preset-selector');
    const val = selector.value;
    const editor = document.getElementById('jd-editor');
    const customBadge = document.getElementById('custom-jd-badge');

    let text = '';
    if (val === 'custom') {
        customBadge.classList.remove('hidden');
        editor.placeholder = "Paste or type any custom Job Description here...";
        editor.value = '';
        editor.focus();
        renderJDSkillsTags([]);
        return;
    } else {
        customBadge.classList.add('hidden');
    }

    if (val === 'backend') {
        text = `Backend Software Engineer Position:
We are looking for a Senior Backend Software Engineer with 3+ years of experience in Python, SQL, REST APIs, and AWS cloud infrastructure.
Required Skills: Python, Django, Flask, SQL, AWS, Docker, Git, CI/CD, REST APIs, Agile.
Preferred Skills: Airflow, Kubernetes, Terraform, Kafka, ETL pipelines.
Degree: BS or MS in Computer Science or related engineering field.`;
    } else if (val === 'frontend') {
        text = `Frontend Web Developer Position:
Looking for a passionate Frontend Developer with 2+ years of hands-on experience in modern React, JavaScript, HTML5/CSS3, and Node.js.
Required Skills: React, JavaScript, TypeScript, HTML, CSS, Git, REST API, Webpack.
Preferred Skills: Next.js, Redux, TailwindCSS, Jest testing.`;
    } else if (val === 'data') {
        text = `Data Scientist / ML Engineer Position:
We are seeking a Data Scientist with experience in Machine Learning, PyTorch, Pandas, Scikit-learn, Python, and SQL.
Required Skills: Python, Machine Learning, Deep Learning, PyTorch, Scikit-learn, Pandas, Data Analysis, SQL.
Preferred Skills: NLP, Computer Vision, Docker, Airflow.`;
    } else if (val === 'current') {
        await loadActiveJD();
        return;
    }

    editor.value = text;
    await saveJD(text);
}

// Handle Custom JD Typing in Real-Time
let typingTimer;
function handleJDTyping() {
    clearTimeout(typingTimer);
    typingTimer = setTimeout(async () => {
        const text = document.getElementById('jd-editor').value;
        if (text.trim()) {
            await saveJD(text);
        }
    }, 600);
}

// Save Active/Custom JD to Backend
async function saveJD(text) {
    try {
        const res = await fetch('/api/jd', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: text })
        });
        const data = await res.json();
        if (data.extracted_skills) {
            renderJDSkillsTags(data.extracted_skills);
        }
    } catch (e) {
        console.error('Failed to save JD:', e);
    }
}

// Drag & Drop File Upload Setup
function setupDragAndDrop() {
    const zone = document.getElementById('drop-zone');
    ['dragenter', 'dragover'].forEach(eventName => {
        zone.addEventListener(eventName, (e) => {
            e.preventDefault();
            zone.classList.add('dragover');
        }, false);
    });
    ['dragleave', 'drop'].forEach(eventName => {
        zone.addEventListener(eventName, (e) => {
            e.preventDefault();
            zone.classList.remove('dragover');
        }, false);
    });

    zone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        handleFileUpload(files);
    });
}

// Handle Resume File Uploads (Saves files and updates list, screening only starts when clicking Screen & Rank Candidates)
async function handleFileUpload(files) {
    if (!files || files.length === 0) return;
    const formData = new FormData();
    for (let i = 0; i < files.length; i++) {
        formData.append('files', files[i]);
    }

    try {
        const res = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });
        const data = await res.json();
        if (data.status === 'success') {
            renderUploadedFilesList(data.resumes || []);
            document.getElementById('stat-count').innerText = data.total || 0;
        }
    } catch (e) {
        alert('File upload failed: ' + e);
    }
}

// Fetch List of Resumes & Update UI
async function fetchResumesList() {
    try {
        const source = document.querySelector('input[name="resume_source"]:checked').value;
        const res = await fetch(`/api/resumes?source=${source}`);
        const data = await res.json();
        const list = data.resumes || [];
        document.getElementById('stat-count').innerText = data.total || list.length;
        renderUploadedFilesList(list);
    } catch (e) {
        console.error('Failed to fetch resumes:', e);
    }
}

// Render active files list chips
function renderUploadedFilesList(files) {
    const container = document.getElementById('uploaded-files-list');
    if (!files || files.length === 0) {
        container.innerHTML = '<span class="tag tag-dim">No resume files active</span>';
        return;
    }

    container.innerHTML = files.map(f => {
        const isUploaded = f.type === 'uploaded';
        const chipClass = isUploaded ? 'file-chip chip-uploaded' : 'file-chip chip-sample';
        const icon = isUploaded ? 'fa-cloud-arrow-up' : 'fa-file-lines';
        const deleteBtn = isUploaded ? 
            `<button class="btn-chip-remove" onclick="deleteUploadedResume('${f.name}', event)" title="Delete ${f.name}"><i class="fa-solid fa-xmark"></i></button>` : '';

        return `<span class="${chipClass}">
            <i class="fa-solid ${icon}"></i> ${f.name} (${f.formatted_size || 'File'}) ${deleteBtn}
        </span>`;
    }).join('');
}

// Delete an uploaded resume (Updates file list, screening only starts when clicking Screen & Rank Candidates)
async function deleteUploadedResume(filename, event) {
    if (event) event.stopPropagation();
    if (!confirm(`Are you sure you want to delete "${filename}"?`)) return;

    try {
        const res = await fetch(`/api/resumes/${encodeURIComponent(filename)}`, {
            method: 'DELETE'
        });
        const data = await res.json();
        if (data.status === 'success') {
            document.getElementById('stat-count').innerText = data.total || 0;
            renderUploadedFilesList(data.resumes || []);
        } else {
            alert('Delete failed: ' + data.message);
        }
    } catch (e) {
        alert('Delete request error: ' + e);
    }
}



// Run AI Resume Screening
async function runScreening() {
    const jdText = document.getElementById('jd-editor').value.trim();
    const useLLM = document.getElementById('chk-use-llm').checked;
    const source = document.querySelector('input[name="resume_source"]:checked').value;

    if (!jdText) {
        alert('Please enter or select a Job Description.');
        return;
    }

    // Save JD first
    await saveJD(jdText);

    // Show loading state
    document.getElementById('empty-state').classList.add('hidden');
    document.getElementById('candidate-grid').innerHTML = '';
    document.getElementById('loading-state').classList.remove('hidden');
    document.getElementById('status-text').innerText = 'Screening in Progress...';

    try {
        const res = await fetch('/api/screen', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                jd_text: jdText,
                use_llm: useLLM,
                model: 'gemini-3.6-flash',
                source: source
            })
        });

        const data = await res.json();
        document.getElementById('loading-state').classList.add('hidden');

        if (data.status === 'success') {
            allCandidates = data.candidates || [];
            currentJdSkills = data.jd_skills || [];

            countsMap = {
                total: data.total || allCandidates.length,
                strong: data.strong_count || 0,
                moderate: data.moderate_count || 0,
                low: data.low_count || 0
            };

            updateFilterTabLabels();
            renderJDSkillsTags(currentJdSkills);
            renderCandidates();
            document.getElementById('status-text').innerText = 'Screening Complete';
        } else {
            alert('Screening error: ' + data.message);
            document.getElementById('empty-state').classList.remove('hidden');
        }
    } catch (e) {
        document.getElementById('loading-state').classList.add('hidden');
        alert('Request failed: ' + e);
    }
}

// Update Filter Tab Labels with Dynamic Counts
function updateFilterTabLabels() {
    document.getElementById('tab-all').innerText = `All (${countsMap.total})`;
    document.getElementById('tab-strong').innerText = `Strong Match (>35%) (${countsMap.strong})`;
    document.getElementById('tab-moderate').innerText = `Moderate (20-35%) (${countsMap.moderate})`;
    document.getElementById('tab-low').innerText = `Low Match (<20%) (${countsMap.low})`;
}

// Render JD Skills cloud
function renderJDSkillsTags(skills) {
    const container = document.getElementById('jd-skills-tags');
    if (!skills || skills.length === 0) {
        container.innerHTML = '<span class="tag tag-dim">No specific keywords extracted</span>';
        return;
    }
    container.innerHTML = skills.map(s => `<span class="tag tag-match">${s}</span>`).join('');
}

// Render Candidates Grid
function renderCandidates() {
    const grid = document.getElementById('candidate-grid');
    const searchVal = document.getElementById('search-candidate').value.toLowerCase().trim();

    let filtered = allCandidates.filter(c => {
        if (searchVal) {
            const nameMatch = c.name ? c.name.toLowerCase().includes(searchVal) : false;
            const fileMatch = c.file_name ? c.file_name.toLowerCase().includes(searchVal) : false;
            const skillMatch = c.skills ? c.skills.some(s => s.toLowerCase().includes(searchVal)) : false;
            const eduMatch = c.education ? c.education.some(e => e.toLowerCase().includes(searchVal)) : false;
            
            const expVal = c.years_experience !== undefined && c.years_experience !== null ? c.years_experience : 0;
            const expMatch = `${expVal}`.includes(searchVal) ||
                             `${expVal} yrs`.toLowerCase().includes(searchVal) ||
                             `${expVal} years`.toLowerCase().includes(searchVal);

            const reasonMatch = c.reasoning ? c.reasoning.toLowerCase().includes(searchVal) : false;

            const matchSearch = nameMatch || fileMatch || skillMatch || eduMatch || expMatch || reasonMatch;
            if (!matchSearch) return false;
        }

        // Score category filter
        if (activeFilter === 'strong') return c.final_score >= 0.35;
        if (activeFilter === 'moderate') return c.final_score >= 0.20 && c.final_score < 0.35;
        if (activeFilter === 'low') return c.final_score < 0.20;
        return true;
    });


    if (filtered.length === 0) {
        grid.innerHTML = `<div class="empty-state">
            <i class="fa-solid fa-filter-circle-xmark"></i>
            <p>No candidates match your current search/filter criteria.</p>
        </div>`;
        return;
    }

    grid.innerHTML = filtered.map(c => {
        const scoreClass = c.final_score >= 0.35 ? 'score-high' : (c.final_score >= 0.20 ? 'score-mid' : 'score-low');
        const matchedSkills = c.skills.slice(0, 5).map(s => `<span class="tag tag-match">${s}</span>`).join('');
        const expText = c.years_experience > 0 ? `${c.years_experience} Yrs Exp` : 'Entry Level';
        
        const typeTag = c.file_type === 'uploaded' ? 
            '<span class="type-tag tag-uploaded">Uploaded</span>' : 
            '<span class="type-tag tag-sample">Sample</span>';

        return `<div class="candidate-card" data-rank="${c.rank}" onclick="openModal(${c.rank})">
            <div class="card-top">
                <div class="card-rank">#${c.rank}</div>
                <div class="cand-name-box">
                    <h3>${c.name} ${typeTag}</h3>
                    <span class="file-sub">${c.file_name}</span>
                </div>
                <div class="score-badge ${scoreClass}">${c.final_score.toFixed(3)}</div>
            </div>

            <div class="reason-preview">
                ${c.reasoning || 'Template matching score analysis.'}
            </div>

            <div class="tag-cloud">
                <span class="tag tag-dim"><i class="fa-solid fa-briefcase"></i> ${expText}</span>
                ${matchedSkills}
            </div>
        </div>`;
    }).join('');
}

// Filter Tab Switcher
function setFilter(filter, el) {
    activeFilter = filter;
    document.querySelectorAll('.filter-tab').forEach(t => t.classList.remove('active'));
    el.classList.add('active');
    renderCandidates();
}

function filterCandidates() {
    renderCandidates();
}

// Candidate Detail Modal
function openModal(rank) {
    const cand = allCandidates.find(c => c.rank === rank);
    if (!cand) return;

    document.getElementById('modal-rank').innerText = `#${cand.rank}`;
    document.getElementById('modal-name').innerText = cand.name;
    document.getElementById('modal-filename').innerText = cand.file_name;
    document.getElementById('modal-type-badge').innerText = cand.file_type === 'uploaded' ? 'Uploaded Resume' : 'Sample Resume';
    document.getElementById('modal-score').innerText = cand.final_score.toFixed(3);
    document.getElementById('modal-sim').innerText = (cand.similarity_score * 100).toFixed(1) + '%';
    document.getElementById('modal-overlap').innerText = (cand.skill_overlap_score * 100).toFixed(1) + '%';
    document.getElementById('modal-exp').innerText = cand.years_experience > 0 ? `${cand.years_experience} Yrs` : '0 Yrs';

    document.getElementById('modal-reasoning').innerText = cand.reasoning || 'No reasoning available.';
    
    // Skills Cloud in Modal
    const modalSkills = document.getElementById('modal-skills');
    modalSkills.innerHTML = cand.skills.map(s => `<span class="tag tag-match">${s}</span>`).join('') +
                            cand.education.map(e => `<span class="tag tag-dim">${e}</span>`).join('');

    document.getElementById('modal-resume-text').innerText = cand.raw_text || 'No text snippet.';

    document.getElementById('detail-modal').classList.remove('hidden');
}

function closeModal() {
    document.getElementById('detail-modal').classList.add('hidden');
}

// Download output CSV/JSON
function downloadFile(filename) {
    window.location.href = `/api/download/${filename}`;
}
