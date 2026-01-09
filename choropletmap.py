import pandas as pd
import geopandas as gpd
from shapely.geometry import Point
import folium
from folium.plugins import MarkerCluster

# Step 1: Load Tamil Nadu geojson polygons
wards_gdf = gpd.read_file('TamilNadu.geojson')  # Your Tamil Nadu GeoJSON file

# Step 2: Load CSV locations with Safety_Zone info and create point geometries
df = pd.read_csv('safety_score_20250912_233043.csv')  # Use your generated CSV filename with Safety_Zone column
points_gdf = gpd.GeoDataFrame(df,
    geometry=gpd.points_from_xy(df['Longitude'], df['Latitude']),
    crs=wards_gdf.crs
)

# Step 3: Spatial join – assign each point to a polygon using 'intersects'
# Use appropriate GeoJSON property key for Tamil Nadu districts to match your CSV locations
joined = gpd.sjoin(points_gdf, wards_gdf, how='left', predicate='intersects')

# Step 4: Merge Safety_Zone info to ward polygons for mapping
# Adjust the join column names if Tamil Nadu GeoJSON uses different property name, e.g., "Dist_Name"
wards_gdf = wards_gdf.merge(
    joined[['Dist_Name', 'Safety_Zone']],  # Replace 'Dist_Name' with your GeoJSON location property name
    left_on='Dist_Name',                   # Replace if different in your GeoJSON
    right_on='Dist_Name',
    how='left'
)

# Step 5: Color mapping based on Safety_Zone
def zone_color(zone):
    if pd.isna(zone):
        return '#b7fbb7'  # Light green for missing data
    elif zone == "Safe Zone":
        return 'yellow'
    elif zone == "Moderate Zone":
        return 'orange'
    else:  # Risky Zone
        return 'red'

# Step 6: Create the map centered over Tamil Nadu (adjust center coordinates and zoom)
tamilnadu_map = folium.Map(location=[11.1271, 78.6569], zoom_start=7)

# Step 7: Add polygons colored by Safety_Zone
for _, row in wards_gdf.iterrows():
    folium.GeoJson(
        row['geometry'],
        style_function=lambda feature, zone=row['Safety_Zone']: {
            'fillColor': zone_color(zone),
            'color': 'black',
            'weight': 0.8,
            'fillOpacity': 0.7
        },
        highlight_function=lambda x: {'weight': 3, 'color': 'blue'},
        tooltip=f"{row['Dist_Name']}<br>Safety Zone: {row['Safety_Zone']}"
    ).add_to(tamilnadu_map)

# Step 8: Add point markers clustered with tooltips
marker_cluster = MarkerCluster().add_to(tamilnadu_map)
for _, row in df.iterrows():
    folium.Marker(
        location=[row['Latitude'], row['Longitude']],
        tooltip=f"{row['Location']}: {row['Safety_Zone']}"
    ).add_to(marker_cluster)

# Step 9: Save interactive map HTML
tamilnadu_map.save("tamilnadu_safety_zone_choropleth.html")
print("Map saved as 'tamilnadu_safety_zone_choropleth.html'")
