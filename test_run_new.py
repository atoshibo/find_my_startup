import requests
import json
import time
import sys

# Create a test run
print("Creating test run...")
response = requests.post(
    "http://localhost:8000/api/v1/runs",
    json={
        "seed_topics": ["AI compliance micro-saas"],
        "max_pages_per_query": 3,
        "languages_core": ["en"],
        "strict_robots": True,
    },
    headers={"Content-Type": "application/json"},
)

if response.status_code != 200:
    print(f"Error creating run: {response.status_code}")
    print(response.text)
    sys.exit(1)

run_data = response.json()
run_id = run_data["id"]
print(f"[OK] Created run {run_id}")
print(f"  Status: {run_data.get('status')}")
print(f"  Seed topics: {run_data.get('seed_topics')}")
print(f"  Languages: {run_data.get('languages_core')}")

# Monitor progress
print("\nMonitoring run progress...")
max_wait = 120  # 2 minutes
start_time = time.time()
last_status = None

while time.time() - start_time < max_wait:
    status_response = requests.get(f"http://localhost:8000/api/v1/runs/{run_id}")
    if status_response.status_code != 200:
        print(f"Error fetching run status: {status_response.status_code}")
        break
    
    status_data = status_response.json()
    current_status = status_data.get('status')
    
    if current_status != last_status:
        print(f"\n[{time.strftime('%H:%M:%S')}] Status: {current_status}")
        print(f"  Queries generated: {status_data.get('queries_generated', 0)}")
        print(f"  Pages fetched: {status_data.get('pages_fetched', 0)}")
        print(f"  Pages blocked: {status_data.get('pages_blocked', 0)}")
        print(f"  Pages parsed: {status_data.get('pages_parsed', 0)}")
        print(f"  Startups extracted: {status_data.get('startups_extracted', 0)}")
        print(f"  Clusters formed: {status_data.get('clusters_formed', 0)}")
        last_status = current_status
    
    if current_status in ['completed', 'failed']:
        break
    
    time.sleep(5)

# Final status
print("\n" + "="*60)
print("FINAL RUN STATUS")
print("="*60)
status_response = requests.get(f"http://localhost:8000/api/v1/runs/{run_id}")
if status_response.status_code == 200:
    final_data = status_response.json()
    print(f"Run ID: {run_id}")
    print(f"Status: {final_data.get('status')}")
    print(f"Queries Generated: {final_data.get('queries_generated', 0)}")
    print(f"Pages Fetched: {final_data.get('pages_fetched', 0)}")
    print(f"Pages Blocked: {final_data.get('pages_blocked', 0)}")
    print(f"Pages Parsed: {final_data.get('pages_parsed', 0)}")
    print(f"Startups Extracted: {final_data.get('startups_extracted', 0)}")
    print(f"Clusters Formed: {final_data.get('clusters_formed', 0)}")
    
    # Try to get startups
    startups_response = requests.get(f"http://localhost:8000/api/v1/runs/{run_id}/startups")
    if startups_response.status_code == 200:
        startups = startups_response.json()
        print(f"\nStartups found: {len(startups.get('value', []))}")
        if startups.get('value'):
            print("\nFirst startup:")
            print(json.dumps(startups['value'][0], indent=2))
    
    # Try to get concepts
    concepts_response = requests.get(f"http://localhost:8000/api/v1/runs/{run_id}/concepts")
    if concepts_response.status_code == 200:
        concepts = concepts_response.json()
        print(f"\nConcepts found: {len(concepts.get('value', []))}")
        if concepts.get('value'):
            print("\nFirst concept:")
            print(json.dumps(concepts['value'][0], indent=2))
    
    # Try CSV export
    csv_response = requests.get(f"http://localhost:8000/api/v1/runs/{run_id}/export/csv")
    if csv_response.status_code == 200:
        csv_lines = csv_response.text.split('\n')
        print(f"\nCSV Export: {len(csv_lines)} lines")
        if len(csv_lines) > 1:
            print("CSV Header:", csv_lines[0])
            if len(csv_lines) > 1:
                print("First data row:", csv_lines[1][:200] if len(csv_lines[1]) > 200 else csv_lines[1])

