import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
from datetime import datetime
import logging
from urllib.parse import quote
import json
from shapely.geometry import shape
from concurrent.futures import ThreadPoolExecutor, as_completed

# ==============================
# Logging Setup
# ==============================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ==============================
# Adjustable Parameters
# ==============================
MAX_THREADS = 20               # Increase or decrease for concurrency tuning
REQUEST_DELAY = 0.3            # Delay between requests per thread in seconds

# ==============================
# Flexible GeoJSON Extraction Function
# ==============================
def extract_locations_from_geojson(geojson_path, location_key="Dist_Name", output_csv='locations.csv'):
    with open(geojson_path, 'r', encoding='utf-8') as f:
        gj = json.load(f)

    locations = []
    for feature in gj['features']:
        props = feature['properties']
        # Use provided location_key, or auto-detect if not found
        key = location_key if location_key in props else next((k for k, v in props.items() if isinstance(v, str)), None)
        if key is None:
            raise ValueError("No suitable text property found for location name in GeoJSON.")
        location_name = props[key]
        geom = shape(feature['geometry'])
        centroid = geom.centroid
        locations.append({
            'Location': location_name,
            'Latitude': centroid.y,
            'Longitude': centroid.x
        })

    df = pd.DataFrame(locations)
    df.to_csv(output_csv, index=False)
    logger.info(f"Extracted {len(locations)} locations using key '{key}' to '{output_csv}'")
    return output_csv

# ==============================
# Web scraping parameters
# ==============================
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

CRIME_KEYWORDS = [
    'murder', 'robbery', 'theft', 'burglary', 'assault', 'kidnapping', 'rape', 'fraud',
    'violence', 'attack', 'crime', 'police', 'arrest', 'criminal', 'harassment',
    'molestation', 'chain snatching', 'pickpocket', 'cybercrime', 'scam', 'cheating',
    'domestic violence', 'stalking', 'eve teasing', 'accident', 'hit and run'
]

# ==============================
# News Search Functions with polite delay
# ==============================
def search_google_news(location, keywords):
    crime_count = 0
    search_terms = [f"{location} {keyword}" for keyword in keywords[:5]]

    for search_term in search_terms:
        try:
            query = quote(f"{search_term} tamil nadu")
            url = f"https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
            response = requests.get(url, headers=HEADERS, timeout=10)

            if response.status_code == 200:
                soup = BeautifulSoup(response.content, 'xml')
                items = soup.find_all('item')[:10]
                for item in items:
                    title = item.find('title').text if item.find('title') else ""
                    description = item.find('description').text if item.find('description') else ""
                    pub_date = item.find('pubDate').text if item.find('pubDate') else ""

                    if any(year in pub_date for year in ['2022', '2023', '2024', '2025']):
                        text_content = (title + " " + description).lower()
                        if any(keyword in text_content for keyword in CRIME_KEYWORDS):
                            if location.lower() in text_content:
                                crime_count += 1
            time.sleep(REQUEST_DELAY)
        except Exception as ex:
            logger.warning(f"Exception in Google News search for {location}: {ex}")
            time.sleep(REQUEST_DELAY)

    return crime_count

def search_times_of_india(location):
    crime_count = 0
    base_url = "https://timesofindia.indiatimes.com"
    try:
        search_url = f"{base_url}/topic/{quote(location.replace(' ', '-'))}"
        response = requests.get(search_url, headers=HEADERS, timeout=10)

        if response.status_code == 200:
            soup = BeautifulSoup(response.content, 'html.parser')
            articles = soup.find_all('a', href=True)

            for article in articles[:20]:
                text = article.get_text().lower()
                if location.lower() in text and any(crime_word in text for crime_word in CRIME_KEYWORDS):
                    crime_count += 1
        time.sleep(REQUEST_DELAY)
    except Exception as ex:
        logger.warning(f"Exception in Times of India search for {location}: {ex}")
        time.sleep(REQUEST_DELAY)
    return crime_count

def search_deccan_herald(location):
    crime_count = 0
    base_url = "https://www.deccanherald.com"
    try:
        search_url = f"{base_url}/state/tamil-nadu"
        response = requests.get(search_url, headers=HEADERS, timeout=10)

        if response.status_code == 200:
            soup = BeautifulSoup(response.content, 'html.parser')
            articles = soup.find_all(['a', 'div'], class_=['story-card', 'headline'])

            for article in articles[:30]:
                text = article.get_text().lower()
                if location.lower() in text and any(keyword in text for keyword in CRIME_KEYWORDS):
                    crime_count += 1
        time.sleep(REQUEST_DELAY)
    except Exception as ex:
        logger.warning(f"Exception in Deccan Herald search for {location}: {ex}")
        time.sleep(REQUEST_DELAY)
    return crime_count

# ==============================
# Crime Data + Safety Score
# ==============================
def get_crime_data(location):
    google_crimes = search_google_news(location, CRIME_KEYWORDS)
    toi_crimes = search_times_of_india(location)
    dh_crimes = search_deccan_herald(location)

    total_crime_count = google_crimes + toi_crimes + dh_crimes
    max_expected_crimes = 100
    normalized_crime_index = min(1.0, total_crime_count / max_expected_crimes)
    return total_crime_count, normalized_crime_index

def calculate_safety_score(crime_index):
    crime_safety = max(0, 1 - crime_index)
    return round(crime_safety, 3)

# ==============================
# Parallel Processing Function with thread size tuning
# ==============================
def analyze_location(name, lat, lon):
    try:
        crime_count, crime_index = get_crime_data(name)
        safety_score = calculate_safety_score(crime_index)
        logger.info(f"✅ {name}: Crimes={crime_count}, Score={safety_score}")
        return {
            "Location": name,
            "Latitude": lat,
            "Longitude": lon,
            "Total_Crime_Count": crime_count,
            "Safety_Score": safety_score
        }
    except Exception as e:
        logger.error(f"Error analyzing {name}: {e}")
        return None

# ==============================
# Zone Classification Function
# ==============================
def categorize_zone_fixed(df):
    max_crime = df['Total_Crime_Count'].max()
    low_threshold = max_crime / 3
    high_threshold = (2 * max_crime) / 3

    def get_zone(count):
        if count <= low_threshold:
            return "Safe Zone"
        elif count <= high_threshold:
            return "Moderate Zone"
        else:
            return "Risky Zone"

    def get_color(count):
        if count <= low_threshold:
            return "#FFFF00"  # Yellow for Safe Zone
        elif count <= high_threshold:
            return "#FFA500"  # Orange for Moderate Zone
        else:
            return "#FF0000"  # Red for Risky Zone

    df['Safety_Zone'] = df['Total_Crime_Count'].apply(get_zone)
    df['Zone_Color'] = df['Total_Crime_Count'].apply(get_color)
    return df

# ==============================
# Main Function
# ==============================
def main():
    geojson_path = "TamilNadu.geojson"  # Use your actual filename
    csv_file = extract_locations_from_geojson(geojson_path, location_key="Dist_Name")

    locations_df = pd.read_csv(csv_file)
    LOCATIONS = {row['Location']: (row['Latitude'], row['Longitude']) for _, row in locations_df.iterrows()}

    results = []
    logger.info(f"🚀 Starting Safety Score Generator with {MAX_THREADS} threads...")

    with ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        futures = {executor.submit(analyze_location, name, lat, lon): name for name, (lat, lon) in LOCATIONS.items()}

        for future in as_completed(futures):
            result = future.result()
            if result:
                results.append(result)

    if results:
        df = pd.DataFrame(results)
        df = df.sort_values('Safety_Score', ascending=False)
        df = categorize_zone_fixed(df)

        filename = f"safety_score_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        df.to_csv(filename, index=False)

        print("\n" + "=" * 70)
        print("SAFETY SCORE SUMMARY")
        print("=" * 70)
        print(f"{'Location':<30} {'Crimes':<10} {'Safety Score':<15} {'Zone':<15}")
        print("-" * 70)
        for _, row in df.iterrows():
            print(f"{row['Location']:<30} {row['Total_Crime_Count']:<10} {row['Safety_Score']:<15} {row['Safety_Zone']:<15}")

        print(f"\n📄 CSV saved to: {filename}")
    else:
        logger.error("No data was collected.")

if __name__ == "__main__":
    main()
