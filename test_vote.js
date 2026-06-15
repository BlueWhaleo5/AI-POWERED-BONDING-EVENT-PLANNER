import { chromium } from 'playwright';

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext();
  const page = await context.newPage();

  page.on('console', msg => {
    if (msg.type() === 'error') {
      console.log(`PAGE ERROR: ${msg.text()}`);
    } else {
      console.log(`PAGE LOG: ${msg.text()}`);
    }
  });

  page.on('pageerror', error => {
    console.log(`PAGE CRASH ERROR: ${error.message}`);
  });

  try {
    // 1. We don't want to go through the whole Next.js flow if we can just test the public token API directly
    // Let's directly hit the API first to create a proposal and a token
    const resAuth = await fetch('http://localhost:8000/api/v1/auth/login', {
      method: 'POST',
      body: new URLSearchParams({
        'username': 'demo@bondai.com',
        'password': 'password123'
      })
    });
    const authData = await resAuth.json();
    const token = authData.access_token;

    const resProposal = await fetch('http://localhost:8000/api/v1/proposals/generate', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({
        input_matrix: {
          budget_total: 100000000,
          team_size: 20,
          city: "Ho Chi Minh City",
          duration_days: 1,
          objectives: ["Bonding"],
          soft_requirements: "Nothing",
          excluded_activities: []
        }
      })
    });
    const propData = await resProposal.json();
    const proposalId = propData.id;

    const resShare = await fetch(`http://localhost:8000/api/v1/proposals/${proposalId}/share`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${token}`
      },
      body: JSON.stringify({ expires_hours: 168 })
    });
    const shareData = await resShare.json();
    
    // shareData.voting_url will be /vote/UUID
    console.log("Got Voting URL:", shareData.voting_url);

    // 2. Load the page in Playwright
    const fullUrl = `http://localhost:3000${shareData.voting_url}`;
    console.log(`Navigating to ${fullUrl}`);
    
    await page.goto(fullUrl, { waitUntil: 'networkidle' });
    console.log("Page loaded. Checking for 'failed to fetch' or errors...");
    
    // Wait a bit to ensure useEffect runs
    await page.waitForTimeout(2000);
    
    const title = await page.title();
    console.log("Page title:", title);
    
    // Check if there is any error div
    const errorText = await page.evaluate(() => {
      const el = document.querySelector('.text-red-500');
      return el ? el.textContent : null;
    });
    
    if (errorText) {
      console.log("FOUND ERROR ON UI:", errorText);
    } else {
      console.log("UI loaded successfully without error text.");
    }
    
  } catch (e) {
    console.error("Test script failed:", e);
  } finally {
    await browser.close();
  }
})();
