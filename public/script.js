// DOM Elements
const toggleButton = document.getElementById('toggle-button');
const closeButton = document.getElementById('close-button');
const sidebar = document.getElementById('sidebar');
const resizeHandle = document.getElementById('resize-handle');
const locationBtn = document.getElementById('locationBtn');
const imageUploadBtn = document.getElementById('imageUploadBtn');
const imageUploadInput = document.getElementById('imageUpload');
const userInput = document.getElementById('userInput');
const chatbox = document.getElementById('chatbox');
const themeToggle = document.getElementById('theme-toggle');
const themeIcon = document.getElementById('theme-icon');
const sendBtn = document.getElementById('sendBtn');

const actionButtons = [sendBtn, locationBtn, imageUploadBtn];

// All text from the user, the server or Google is escaped before it reaches the page.
function escapeHtml(value) {
  const el = document.createElement('div');
  el.textContent = String(value ?? '');
  return el.innerHTML.replace(/"/g, '&quot;');
}

// Sidebar Toggle
function toggleSidebar() {
  const isOpen = sidebar.classList.contains('open');
  if (isOpen) {
    // Closing the sidebar
    sidebar.classList.remove('open');
    // Explicitly clear the inline width style
    sidebar.style.width = '';
    // Ensure transition is on for the closing animation
    // This is handled by restoring originalSidebarTransition in mouseup or if not resizing
    // If you didn't resize, the CSS transition is already active.
    // If you did resize, mouseup restores it.
    toggleButton.classList.remove('hidden');
  } else {
    // Opening the sidebar
    sidebar.classList.add('open');
    toggleButton.classList.add('hidden'); // Hide toggle button
    // When opening, ensure the width is based on CSS (default or media query)
    // No need to set inline width here, CSS handles it.
  }
}

// Theme Management
function updateThemeIcon(theme) {
  if (theme === 'white') {
    themeIcon.innerHTML = '<path d="M17.293 13.293A8 8 0 016.707 2.707a8.001 8.001 0 1010.586 10.586z" />';
  } else {
    themeIcon.innerHTML = '<path d="M10 2a1 1 0 011 1v1a1 1 0 11-2 0V3a1 1 0 011-1zm4 8a4 4 0 11-8 0 4 4 0 018 0zm-.464 4.95l.707.707a1 1 0 001.414-1.414l-.707-.707a1 1 0 00-1.414 1.414zm2.12-10.607a1 1 0 010 1.414l-.707.707a1 1 0 11-1.414-1.414l.707-.707a1 1 0 011.414 0zM17 11a1 1 0 100-2h-1a1 1 0 100 2h1zm-7 4a1 1 0 011 1v1a1 1 0 11-2 0v-1a1 1 0 011-1zM5.05 6.464A1 1 0 106.465 5.05l-.708-.707a1 1 0 00-1.414 1.414l.707.707zm1.414 8.486l-.707.707a1 1 0 01-1.414-1.414l.707-.707a1 1 0 011.414 1.414zM4 11a1 1 0 100-2H3a1 1 0 000 2h1z" fill-rule="evenodd" clip-rule="evenodd" />';
  }
}

// Initialize
document.addEventListener('DOMContentLoaded', () => {
  sidebar.classList.remove('open');
  toggleButton.classList.remove('hidden');
  document.getElementById('welcome-timestamp').textContent = getTimestamp();
  
  const savedTheme = localStorage.getItem('theme') || 'present';
  document.body.setAttribute('data-theme', savedTheme);
  updateThemeIcon(savedTheme);
});

// Event Listeners
toggleButton.addEventListener('click', toggleSidebar);
closeButton.addEventListener('click', toggleSidebar);

themeToggle.addEventListener('click', () => {
  const currentTheme = document.body.getAttribute('data-theme') || 'present';
  const newTheme = currentTheme === 'present' ? 'white' : 'present';
  document.body.setAttribute('data-theme', newTheme);
  localStorage.setItem('theme', newTheme);
  updateThemeIcon(newTheme);
});

// Resize Handle
let isResizing = false;
// Store the original transition property value
let originalSidebarTransition = '';

resizeHandle.addEventListener('mousedown', (e) => {
  isResizing = true;
  // Store the current transition style before removing it
  originalSidebarTransition = sidebar.style.transition;
  // Temporarily remove transition for smoother resizing
  sidebar.style.transition = 'none';

  document.body.style.userSelect = 'none';
  document.body.style.cursor = 'ew-resize';
  e.preventDefault();
});

document.addEventListener('mousemove', (e) => {
  if (!isResizing) return;
  const newWidth = Math.max(280, Math.min(window.innerWidth * 0.8, window.innerWidth - e.clientX));
  sidebar.style.width = `${newWidth}px`;
  chatbox.style.overflowX = 'hidden';
});

document.addEventListener('mouseup', () => {
  if (isResizing) {
    isResizing = false;
    // Restore the original transition property after resizing stops
    // If original was empty (like from CSS), setting it to '' makes the CSS rule active again.
    sidebar.style.transition = originalSidebarTransition;

    document.body.style.userSelect = '';
    document.body.style.cursor = '';
    chatbox.style.overflowX = 'auto';
  }
});

// Utility Functions
function getTimestamp() {
  return new Date().toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true });
}

function typeMessageContent(element, text, speed = 15, onComplete = null) {
  element.style.whiteSpace = 'pre-line';
  const step = text.length > 100 ? 3 : 1;
  let shown = 0;
  function type() {
    shown += step;
    element.textContent = text.slice(0, shown);
    chatbox.scrollTop = chatbox.scrollHeight;
    if (shown < text.length) setTimeout(type, speed);
    else if (onComplete) onComplete();
  }
  type();
}

function setButtonsDisabled(disabled) {
  actionButtons.forEach(btn => btn.disabled = disabled);
  userInput.disabled = disabled;
}

// Loader Functions
function showWaveLoader() {
  const loaderId = 'wave-loader-container';
  if (document.getElementById(loaderId)) return;

  chatbox.insertAdjacentHTML('beforeend', `
    <div class="flex items-start space-x-2 pop-in" id="${loaderId}">
      <div class="h-7 w-7 rounded-full accent-gradient flex items-center justify-center flex-shrink-0">
        <svg class="h-4 w-4 text-white animate-spin" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M10 3a7 7 0 100 14 7 7 0 000-14zM2 10a8 8 0 1116 0 8 8 0 01-16 0z" clip-rule="evenodd" />
          <path d="M10 2a8 8 0 015.657 2.343l-1.414 1.414A6 6 0 1010 16V2z" />
        </svg>
      </div>
      <div class="chat-bubble chat-bubble-bot flex items-center p-3">
        <div class="wave-loader">
          <div class="wave-bar"></div><div class="wave-bar"></div><div class="wave-bar"></div><div class="wave-bar"></div>
        </div>
      </div>
    </div>
  `);
  chatbox.scrollTop = chatbox.scrollHeight;
}

function removeWaveLoader() {
  document.getElementById("wave-loader-container")?.remove();
}

// Message Display Functions
function displayBotMessage(responseData) {
  removeWaveLoader();
  let messageContentHtml;

  if (typeof responseData === 'string') {
    messageContentHtml = responseData;
  } else if (responseData && typeof responseData === 'object') {
    if (responseData.type === 'parking_list' && responseData.places) {
      messageContentHtml = `<div class="response-card"><p class="text-sm font-semibold mb-2">${escapeHtml(responseData.title)}</p><div class="parking-cards-container">`;
      responseData.places.forEach(p => {
        messageContentHtml += `
          <div class="parking-card">
            <p class="text-sm font-semibold mb-1">${escapeHtml(p.name)}</p>
            <p class="text-xs text-[var(--subtext-color)] mb-2">${escapeHtml(p.address)}</p>
            <p class="text-xs mb-2"><span>📏 ${escapeHtml(p.distance_str)}</span> | <span>⭐ ${escapeHtml(p.rating)}</span> | <span class="${p.status === 'Open' ? 'text-green-400' : (p.status === 'Closed' ? 'text-red-400' : '')}">🕒 ${escapeHtml(p.status)}</span></p>
            <a href="${escapeHtml(p.google_maps_url)}" target="_blank" rel="noopener" class="map-link text-xs">View on Map ↗</a>
          </div>`;
      });
      messageContentHtml += '</div></div>';
    } else if (responseData.type === 'vehicle_details' && responseData.details) {
      messageContentHtml = `<div class="response-card"><p class="text-sm font-semibold mb-2">${escapeHtml(responseData.title)}</p><ul class="space-y-1.5">`;
      responseData.details.forEach(d => {
        messageContentHtml += `<li class="text-xs"><strong>${escapeHtml(d.label)}:</strong> ${escapeHtml(d.value)}</li>`;
      });
      messageContentHtml += '</ul></div>';
    } else {
      messageContentHtml = "Received complex data I can't display properly. Try rephrasing.";
      console.warn("Unhandled object response:", responseData);
    }
  } else {
    messageContentHtml = "Sorry, I received an empty or unreadable response. Please try again.";
  }

  const messageId = `msg-${Date.now()}`;
  chatbox.insertAdjacentHTML('beforeend', `
    <div class="flex items-start space-x-2 pop-in">
      <div class="h-7 w-7 rounded-full accent-gradient flex items-center justify-center flex-shrink-0">
        <svg class="h-4 w-4 text-white" viewBox="0 0 20 20" fill="currentColor">
          <path d="M2 10a8 8 0 1116 0 8 8 0 01-16 0zm6.39-2.908a.75.75 0 01.766.027l3.5 2.25a.75.75 0 010 1.262l-3.5 2.25A.75.75 0 018 12.25v-4.5a.75.75 0 01.39-.658z" />
        </svg>
      </div>
      <div class="chat-bubble chat-bubble-bot">
        <div class="text-sm bot-message-content" id="${messageId}" style="color: var(--text-color);"></div>
        <div class="timestamp">${getTimestamp()}</div>
      </div>
    </div>
  `);
  
  const messageElement = document.getElementById(messageId);
  if (typeof responseData === 'string') {
    typeMessageContent(messageElement, messageContentHtml, 15, () => {
      setButtonsDisabled(false);
      userInput.focus();
    });
  } else {
    messageElement.innerHTML = messageContentHtml;
    const listItems = messageElement.querySelectorAll('.response-card li');
    listItems.forEach((item, index) => {
      item.style.animationDelay = `${index * 0.07}s`;
      item.classList.add('slide-in-from-left');
    });
    chatbox.scrollTop = chatbox.scrollHeight;
    setButtonsDisabled(false);
    userInput.focus();
  }
}

function displayError(errorMessageText) {
  removeWaveLoader();
  const errorId = `err-${Date.now()}`;
  chatbox.insertAdjacentHTML('beforeend', `
    <div class="flex items-start space-x-2 pop-in">
      <div class="h-7 w-7 rounded-full flex items-center justify-center flex-shrink-0" style="background-color: var(--chat-error-icon-bg);">
        <svg class="h-4 w-4 text-white" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd" />
        </svg>
      </div>
      <div class="chat-bubble chat-bubble-error">
        <p class="text-sm bot-message-content" id="${errorId}" style="color: var(--text-color);"></p>
        <div class="timestamp">${getTimestamp()}</div>
      </div>
    </div>
  `);
  const errorElement = document.getElementById(errorId);
  typeMessageContent(errorElement, errorMessageText, 15, () => {
    setButtonsDisabled(false);
    userInput.focus();
  });
}

// API Functions
async function makeApiCall(endpoint, formData) {
  setButtonsDisabled(true);
  showWaveLoader();
  try {
    const res = await fetch(endpoint, { method: "POST", body: formData });
    if (!res.ok) {
      let errorMsg = `Server error: ${res.status} ${res.statusText}`;
      try {
        const errorData = await res.json();
        if (errorData && errorData.response) errorMsg = errorData.response;
        else if (errorData && errorData.error) errorMsg = errorData.error;
      } catch (e) { }
      throw new Error(errorMsg);
    }
    const data = await res.json();

    if (data.error) {
      displayError(data.error);
    } else if (data.response) {
      displayBotMessage(data.response);
    } else {
      displayError("Received an unexpected response from the server. Please try again.");
    }
  } catch (error) {
    console.error("API Call Error:", error);
    displayError(error.message === 'Failed to fetch' ? 'Could not reach the server. Please check your connection.' : error.message);
  }
}

// Message Handling
async function sendMessage() {
  const message = userInput.value.trim();
  if (!message) {
    userInput.focus();
    return;
  }

  chatbox.insertAdjacentHTML('beforeend', `
    <div class="flex items-start justify-end space-x-2 pop-in">
      <div class="chat-bubble chat-bubble-user">
        <p class="text-sm" style="color: var(--text-color);">${escapeHtml(message)}</p>
        <div class="timestamp">${getTimestamp()}</div>
      </div>
      <div class="h-7 w-7 rounded-full flex items-center justify-center flex-shrink-0" style="background-color: var(--chat-bg);">
        <svg class="h-4 w-4" style="color: var(--text-color);" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M10 9a3 3 0 100-6 3 3 0 000 6zm-7 9a7 7 0 1114 0H3z" clip-rule="evenodd" />
        </svg>
      </div>
    </div>
  `);
  userInput.value = "";
  chatbox.scrollTop = chatbox.scrollHeight;

  const formData = new FormData();
  formData.append('user_input', message);
  
  if (message.toLowerCase().includes("near me") || message.toLowerCase().includes("nearby")) {
    try {
      const position = await new Promise((resolve, reject) => {
        navigator.geolocation.getCurrentPosition(resolve, reject, 
          { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 }
        );
      });
      formData.append('latitude', position.coords.latitude);
      formData.append('longitude', position.coords.longitude);
    } catch (geoError) {
      console.warn("Geolocation failed or denied for 'near me' query:", geoError.message);
    }
  }
  makeApiCall("/query", formData);
}

// Location Button Handler
locationBtn.addEventListener('click', async () => {
  chatbox.insertAdjacentHTML('beforeend', `
    <div class="flex items-start justify-end space-x-2 pop-in">
      <div class="chat-bubble chat-bubble-user">
        <p class="text-sm" style="color: var(--text-color);">Finding parking near my current location 📍</p>
        <div class="timestamp">${getTimestamp()}</div>
      </div>
      <div class="h-7 w-7 rounded-full flex items-center justify-center flex-shrink-0" style="background-color: var(--chat-bg);">
        <svg class="h-4 w-4" style="color: var(--text-color);" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M10 9a3 3 0 100-6 3 3 0 000 6zm-7 9a7 7 0 1114 0H3z" clip-rule="evenodd" />
        </svg>
      </div>
    </div>
  `);
  chatbox.scrollTop = chatbox.scrollHeight;
  setButtonsDisabled(true);

  if (!navigator.geolocation) {
    displayError("Geolocation is not supported by your browser. 😔 Please enter a city name like 'parking in Hyderabad'.");
    return;
  }

  try {
    const position = await new Promise((resolve, reject) => {
      navigator.geolocation.getCurrentPosition(resolve, reject, {
        enableHighAccuracy: true, timeout: 10000, maximumAge: 0
      });
    });

    const formData = new FormData();
    formData.append('user_input', 'Find parking near me');
    formData.append('latitude', position.coords.latitude);
    formData.append('longitude', position.coords.longitude);
    makeApiCall("/query", formData);

  } catch (error) {
    removeWaveLoader();
    let userMessage = "Could not get your location. ";
    if (error.code === error.PERMISSION_DENIED) {
      userMessage += "Please allow location access in your browser settings. You might need to click the 🔒 icon in the address bar, find 'Location', set it to 'Allow' or 'Ask', then refresh the page and try again. Alternatively, type a city name.";
    } else if (error.code === error.POSITION_UNAVAILABLE) {
      userMessage += "Location information is unavailable. Please try again or enter a city name.";
    } else if (error.code === error.TIMEOUT) {
      userMessage += "Request for your location timed out. Please try again or enter a city name.";
    } else {
      userMessage += "An unknown error occurred. Please try entering a city name.";
    }
    displayError(userMessage);
  }
});

// Image Upload Handlers
imageUploadBtn.addEventListener('click', () => imageUploadInput.click());
imageUploadInput.addEventListener('change', () => {
  if (imageUploadInput.files && imageUploadInput.files[0]) {
    chatbox.insertAdjacentHTML('beforeend', `
      <div class="flex items-start justify-end space-x-2 pop-in">
        <div class="chat-bubble chat-bubble-user">
          <p class="text-sm" style="color: var(--text-color);">Uploaded an image for number plate detection 📷</p>
          <div class="timestamp">${getTimestamp()}</div>
        </div>
        <div class="h-7 w-7 rounded-full flex items-center justify-center flex-shrink-0" style="background-color: var(--chat-bg);">
          <svg class="h-4 w-4" style="color: var(--text-color);" viewBox="0 0 20 20" fill="currentColor">
            <path fill-rule="evenodd" d="M10 9a3 3 0 100-6 3 3 0 000 6zm-7 9a7 7 0 1114 0H3z" clip-rule="evenodd" />
          </svg>
        </div>
      </div>
    `);
    chatbox.scrollTop = chatbox.scrollHeight;
    
    const formData = new FormData();
    formData.append('image', imageUploadInput.files[0]);
    makeApiCall("/process_image", formData);
    imageUploadInput.value = "";
  }
}); 