import asyncio
import json
import requests
from playwright.async_api import async_playwright

async def main():
    # 1. Hit API to get token and vote link
    res_auth = requests.post('http://localhost:8000/api/v1/auth/login', data={
        'username': 'demo@bondai.com',
        'password': 'password123'
    })
    token = res_auth.json()['access_token']

    res_prop = requests.post('http://localhost:8000/api/v1/proposals/generate', 
        headers={'Authorization': f'Bearer {token}'},
        json={
            'input_matrix': {
                'budget_total': 100000000,
                'team_size': 20,
                'city': 'Ho Chi Minh City',
                'duration_days': 1,
                'objectives': ['Bonding'],
                'soft_requirements': 'None',
                'excluded_activities': []
            }
        }
    )
    prop_id = res_prop.json()['id']

    res_share = requests.post(f'http://localhost:8000/api/v1/proposals/{prop_id}/share',
        headers={'Authorization': f'Bearer {token}'},
        json={'expires_hours': 168}
    )
    voting_url = res_share.json()['voting_url']
    
    full_url = f"http://localhost:3000{voting_url}"
    print(f"Navigating to {full_url}")

    # 2. Run Playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        
        page.on("console", lambda msg: print(f"PAGE LOG: {msg.text}") if msg.type != 'error' else print(f"PAGE ERROR: {msg.text}"))
        
        await page.goto(full_url, wait_until="networkidle")
        await page.wait_for_timeout(2000)
        
        error_element = await page.query_selector('.text-red-500')
        if error_element:
            text = await error_element.inner_text()
            print(f"FOUND ERROR ON UI: {text}")
        else:
            print("UI loaded successfully without error text.")
            
        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
