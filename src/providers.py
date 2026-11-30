"""TERA-PREDICT Pluggable Data Providers Module.

Provides uniform adapters for:
1. Geocoding (place search & coordinates)
2. Road Routing (driving path polyline)
3. Terrain Elevation (batched digital elevation profiles)

Default provider: FreeKeylessProvider (Photon + Nominatim + OSRM + Open-Meteo).
Optional upgrade providers: ORSProvider, GoogleProvider.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
import json
import logging
import math
import time
from typing import Any
import requests

import config

logger = logging.getLogger("tera_predict.providers")


def decode_google_polyline(polyline_str: str) -> list[list[float]]:
    """Decode a Google encoded polyline string into a list of [lon, lat] coordinates."""
    if not polyline_str:
        return []

    index, lat, lng = 0, 0, 0
    coordinates = []
    length = len(polyline_str)

    while index < length:
        # Decode latitude change
        shift, result = 0, 0
        while True:
            if index >= length:
                break
            b = ord(polyline_str[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        # Decode longitude change
        shift, result = 0, 0
        while True:
            if index >= length:
                break
            b = ord(polyline_str[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlng = ~(result >> 1) if (result & 1) else (result >> 1)
        lng += dlng

        coordinates.append([round(lng * 1e-5, 6), round(lat * 1e-5, 6)])

    return coordinates


class BaseDataProvider(ABC):
    """Abstract Base Class for routing, geocoding, and elevation providers."""

    @abstractmethod
    def geocode(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Search places by query string and return list of matches with coordinates."""
        pass

    @abstractmethod
    def reverse_geocode(self, lat: float, lon: float) -> dict[str, Any]:
        """Convert GPS coordinates to nearest human-readable address."""
        pass

    @abstractmethod
    def get_route(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
    ) -> dict[str, Any]:
        """Fetch driving route between origin and destination."""
        pass

    @abstractmethod
    def get_elevations(self, coordinates: list[list[float]]) -> list[float]:
        """Fetch terrain elevations for a list of [lon, lat] coordinates."""
        pass


class FreeKeylessProvider(BaseDataProvider):
    """Free, keyless provider using open public APIs:

    - Geocoding: Photon API (Komoot/OSM) with Nominatim fallback
    - Routing: OSRM Public Driving API
    - Elevation: Open-Meteo Digital Elevation API (strictly batched <= 90 points/request)
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "TERA-PREDICT-Demo/1.0 (Terrain-Aware EV Energy Assistant)",
            "Accept": "application/json",
        })

    def geocode(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Search places using Photon API, with Nominatim as a reliable fallback."""
        clean_query = query.strip()
        if not clean_query:
            return []

        # 1. Primary: Photon API
        try:
            params = {"q": clean_query, "limit": limit}
            resp = self.session.get(
                config.PHOTON_GEOCODE_URL,
                params=params,
                timeout=config.API_REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = []
                for feature in data.get("features", []):
                    geom = feature.get("geometry", {})
                    coords = geom.get("coordinates", [])
                    props = feature.get("properties", {})
                    if len(coords) >= 2:
                        name_parts = [props.get("name", "")]
                        if props.get("city") and props.get("city") != props.get("name"):
                            name_parts.append(props.get("city"))
                        if props.get("state"):
                            name_parts.append(props.get("state"))
                        if props.get("country"):
                            name_parts.append(props.get("country"))
                        display_name = ", ".join([p for p in name_parts if p])

                        results.append({
                            "name": props.get("name", clean_query),
                            "display_name": display_name or props.get("name", clean_query),
                            "lon": float(coords[0]),
                            "lat": float(coords[1]),
                            "type": props.get("type", "place"),
                            "source": "photon",
                        })
                if results:
                    return results
        except Exception as e:
            logger.warning("Photon geocoding failed for '%s': %s; trying Nominatim fallback", clean_query, e)

        # 2. Fallback: OpenStreetMap Nominatim API
        try:
            params = {
                "q": clean_query,
                "format": "json",
                "limit": limit,
                "addressdetails": 1,
            }
            resp = self.session.get(
                config.NOMINATIM_GEOCODE_URL,
                params=params,
                timeout=config.API_REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = []
                for item in data:
                    results.append({
                        "name": item.get("name") or item.get("display_name", "").split(",")[0],
                        "display_name": item.get("display_name", ""),
                        "lon": float(item["lon"]),
                        "lat": float(item["lat"]),
                        "type": item.get("type", "place"),
                        "source": "nominatim",
                    })
                return results
        except Exception as e:
            logger.error("Nominatim fallback geocoding failed for '%s': %s", clean_query, e)

        return []

    def reverse_geocode(self, lat: float, lon: float) -> dict[str, Any]:
        """Convert GPS coordinates to nearest human-readable address via Nominatim reverse."""
        try:
            params = {
                "lat": f"{lat:.6f}",
                "lon": f"{lon:.6f}",
                "format": "json",
                "zoom": 16,
                "addressdetails": 1,
            }
            resp = self.session.get(
                config.NOMINATIM_REVERSE_URL,
                params=params,
                timeout=config.API_REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                data = resp.json()
                display_name = data.get("display_name", "")
                name = data.get("name") or (display_name.split(",")[0] if display_name else "") or f"{lat:.4f}, {lon:.4f}"
                return {
                    "name": name,
                    "display_name": display_name or name,
                    "lon": lon,
                    "lat": lat,
                    "source": "nominatim_reverse",
                }
        except Exception as e:
            logger.warning("Nominatim reverse geocode error for %f,%f: %s", lat, lon, e)

        return {
            "name": f"{lat:.4f}, {lon:.4f}",
            "display_name": f"GPS Location ({lat:.4f}, {lon:.4f})",
            "lon": lon,
            "lat": lat,
            "source": "gps_fallback",
        }

    def get_route(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
    ) -> dict[str, Any]:
        """Fetch driving route polyline from OSRM."""
        url = f"{config.OSRM_ROUTE_URL}/{origin_lon:.6f},{origin_lat:.6f};{dest_lon:.6f},{dest_lat:.6f}"
        params = {
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
            "annotations": "false",
        }

        retries = config.API_MAX_RETRIES
        last_error = None

        for attempt in range(retries + 1):
            try:
                resp = self.session.get(url, params=params, timeout=config.API_REQUEST_TIMEOUT_SEC)
                if resp.status_code == 200:
                    data = resp.json()
                    routes = data.get("routes", [])
                    if not routes:
                        raise ValueError("No road route found between selected points (OSRM empty routes).")
                    route = routes[0]
                    coords = route.get("geometry", {}).get("coordinates", [])
                    if len(coords) < 2:
                        raise ValueError("Route polyline contains fewer than 2 coordinates.")

                    return {
                        "coordinates": coords,  # List of [lon, lat]
                        "total_distance_m": float(route.get("distance", 0.0)),
                        "total_duration_s": float(route.get("duration", 0.0)),
                        "provider": "osrm",
                    }
                elif resp.status_code == 429:
                    time.sleep(1.0 * (attempt + 1))
                    continue
                else:
                    raise RuntimeError(f"OSRM returned HTTP {resp.status_code}: {resp.text}")
            except Exception as e:
                last_error = e
                if attempt < retries:
                    time.sleep(1.0 * (attempt + 1))
                else:
                    break

        raise RuntimeError(f"Failed to fetch route from OSRM: {last_error}")

    def get_elevations(self, coordinates: list[list[float]]) -> list[float]:
        """Fetch terrain elevations from Open-Meteo with strict chunking (max 90 coordinates per request).

        Handles up to 2 retries with exponential backoff per batch.
        """
        if not coordinates:
            return []

        elevations: list[float] = []
        batch_size = config.ELEVATION_BATCH_SIZE  # 90 points

        for i in range(0, len(coordinates), batch_size):
            batch = coordinates[i : i + batch_size]
            lats = [f"{pt[1]:.6f}" for pt in batch]
            lons = [f"{pt[0]:.6f}" for pt in batch]

            params = {
                "latitude": ",".join(lats),
                "longitude": ",".join(lons),
            }

            batch_elevations = None
            retries = config.API_MAX_RETRIES

            for attempt in range(retries + 1):
                try:
                    resp = self.session.get(
                        config.OPEN_METEO_ELEVATION_URL,
                        params=params,
                        timeout=config.API_REQUEST_TIMEOUT_SEC,
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        raw_elev = data.get("elevation", [])
                        if len(raw_elev) == len(batch):
                            # Replace any None values safely with neighboring points or 0.0
                            cleaned_batch = []
                            for idx, val in enumerate(raw_elev):
                                if val is None or math.isnan(val):
                                    cleaned_batch.append(cleaned_batch[-1] if cleaned_batch else 0.0)
                                else:
                                    cleaned_batch.append(float(val))
                            batch_elevations = cleaned_batch
                            break
                    elif resp.status_code == 429:
                        time.sleep(1.5 * (attempt + 1))
                    else:
                        time.sleep(1.0 * (attempt + 1))
                except Exception as e:
                    logger.warning("Open-Meteo elevation batch %d failed (attempt %d): %s", i // batch_size, attempt, e)
                    time.sleep(1.0 * (attempt + 1))

            if batch_elevations is None:
                # If network fails completely for a batch, extrapolate from last known elevation or fallback
                last_elev = elevations[-1] if elevations else 50.0
                batch_elevations = [last_elev] * len(batch)

            elevations.extend(batch_elevations)

        return elevations


class ORSProvider(BaseDataProvider):
    """OpenRouteService API Provider (Activated when DATA_PROVIDER=ors and ORS_API_KEY is configured)."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": api_key,
            "Accept": "application/json",
            "Content-Type": "application/json",
        })
        self.keyless_fallback = FreeKeylessProvider()

    def geocode(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Geocode using OpenRouteService Pelias endpoint."""
        url = "https://api.openrouteservice.org/geocode/autocomplete"
        try:
            resp = self.session.get(url, params={"text": query, "size": limit}, timeout=config.API_REQUEST_TIMEOUT_SEC)
            if resp.status_code == 200:
                data = resp.json()
                results = []
                for feat in data.get("features", []):
                    coords = feat.get("geometry", {}).get("coordinates", [])
                    props = feat.get("properties", {})
                    if len(coords) >= 2:
                        results.append({
                            "name": props.get("name", query),
                            "display_name": props.get("label", props.get("name", query)),
                            "lon": float(coords[0]),
                            "lat": float(coords[1]),
                            "type": props.get("layer", "place"),
                            "source": "ors",
                        })
                if results:
                    return results
        except Exception as e:
            logger.warning("ORS geocoding failed: %s; falling back to keyless", e)
        return self.keyless_fallback.geocode(query, limit)

    def reverse_geocode(self, lat: float, lon: float) -> dict[str, Any]:
        """Reverse geocode via keyless fallback."""
        return self.keyless_fallback.reverse_geocode(lat, lon)

    def get_route(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
    ) -> dict[str, Any]:
        """Fetch driving route from OpenRouteService Directions v2."""
        url = "https://api.openrouteservice.org/v2/directions/driving-car/geojson"
        body = {
            "coordinates": [[origin_lon, origin_lat], [dest_lon, dest_lat]],
            "elevation": True,
        }
        try:
            resp = self.session.post(url, json=body, timeout=config.API_REQUEST_TIMEOUT_SEC)
            if resp.status_code == 200:
                data = resp.json()
                features = data.get("features", [])
                if features:
                    feat = features[0]
                    coords_3d = feat.get("geometry", {}).get("coordinates", [])
                    summary = feat.get("properties", {}).get("summary", {})
                    # Coords may be [lon, lat, elev]
                    coords_2d = [[c[0], c[1]] for c in coords_3d]
                    return {
                        "coordinates": coords_2d,
                        "total_distance_m": float(summary.get("distance", 0.0)),
                        "total_duration_s": float(summary.get("duration", 0.0)),
                        "provider": "ors",
                    }
        except Exception as e:
            logger.warning("ORS routing failed: %s; falling back to keyless", e)
        return self.keyless_fallback.get_route(origin_lon, origin_lat, dest_lon, dest_lat)

    def get_elevations(self, coordinates: list[list[float]]) -> list[float]:
        """Use Open-Meteo elevation service with batching."""
        return self.keyless_fallback.get_elevations(coordinates)


class GoogleProvider(BaseDataProvider):
    """Google Maps Platform Provider:
    - Routing: Routes API v2 (POST https://routes.googleapis.com/directions/v2:computeRoutes)
    - Autocomplete: Places API (New) & Geocoding API
    - Elevation: Google Elevation API (https://maps.googleapis.com/maps/api/elevation/json)
    - Reverse Geocoding: Google Geocoding API (https://maps.googleapis.com/maps/api/geocode/json)
    """

    def __init__(self, api_key: str):
        self.api_key = api_key.strip()
        self.session = requests.Session()
        self.keyless_fallback = FreeKeylessProvider()

    def geocode(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Search places via Google Places API (New) with Geocoding API and keyless fallbacks."""
        clean_query = query.strip()
        if not clean_query:
            return []

        # 1. Try Google Places API (New) Autocomplete
        try:
            url = config.GOOGLE_PLACES_AUTOCOMPLETE_URL
            headers = {
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
            }
            body = {"input": clean_query}
            resp = self.session.post(url, headers=headers, json=body, timeout=config.API_REQUEST_TIMEOUT_SEC)
            if resp.status_code == 200:
                data = resp.json()
                suggestions = data.get("suggestions", [])
                results = []
                for s in suggestions[:limit]:
                    p = s.get("placePrediction", {})
                    text_obj = p.get("text", {})
                    place_id = p.get("placeId")
                    disp_name = text_obj.get("text", clean_query)
                    primary_name = p.get("structuredFormat", {}).get("mainText", {}).get("text", disp_name)

                    if place_id:
                        geo_url = config.GOOGLE_GEOCODING_API_URL
                        geo_resp = self.session.get(
                            geo_url,
                            params={"place_id": place_id, "key": self.api_key},
                            timeout=config.API_REQUEST_TIMEOUT_SEC,
                        )
                        if geo_resp.status_code == 200:
                            g_data = geo_resp.json()
                            g_res = g_data.get("results", [])
                            if g_res:
                                loc = g_res[0].get("geometry", {}).get("location", {})
                                results.append({
                                    "name": primary_name,
                                    "display_name": disp_name,
                                    "lon": float(loc.get("lng", 0.0)),
                                    "lat": float(loc.get("lat", 0.0)),
                                    "type": "place",
                                    "source": "google_places_new",
                                })
                                continue
                if results:
                    return results
        except Exception as e:
            logger.warning("Google Places API (New) autocomplete error: %s; falling back to Geocoding API", e)

        # 2. Try Google Geocoding API
        try:
            url = config.GOOGLE_GEOCODING_API_URL
            resp = self.session.get(
                url,
                params={"address": clean_query, "key": self.api_key},
                timeout=config.API_REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = []
                for item in data.get("results", [])[:limit]:
                    loc = item.get("geometry", {}).get("location", {})
                    results.append({
                        "name": item.get("formatted_address", clean_query).split(",")[0],
                        "display_name": item.get("formatted_address", clean_query),
                        "lon": float(loc.get("lng", 0.0)),
                        "lat": float(loc.get("lat", 0.0)),
                        "type": "place",
                        "source": "google_geocode",
                    })
                if results:
                    return results
        except Exception as e:
            logger.warning("Google Geocoding API failed: %s; falling back to keyless", e)

        # 3. Fallback to keyless
        return self.keyless_fallback.geocode(clean_query, limit)

    def reverse_geocode(self, lat: float, lon: float) -> dict[str, Any]:
        """Convert GPS coordinates to nearest address via Google Geocoding API."""
        try:
            url = config.GOOGLE_GEOCODING_API_URL
            resp = self.session.get(
                url,
                params={"latlng": f"{lat:.6f},{lon:.6f}", "key": self.api_key},
                timeout=config.API_REQUEST_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                data = resp.json()
                results = data.get("results", [])
                if results:
                    formatted = results[0].get("formatted_address", "")
                    name = formatted.split(",")[0] if formatted else f"{lat:.4f}, {lon:.4f}"
                    return {
                        "name": name,
                        "display_name": formatted or name,
                        "lon": lon,
                        "lat": lat,
                        "source": "google_reverse",
                    }
        except Exception as e:
            logger.warning("Google reverse geocoding failed: %s; falling back to keyless", e)

        return self.keyless_fallback.reverse_geocode(lat, lon)

    def get_route(
        self,
        origin_lon: float,
        origin_lat: float,
        dest_lon: float,
        dest_lat: float,
    ) -> dict[str, Any]:
        """Fetch driving route via Google Routes API v2 (modern computeRoutes)."""
        url = config.GOOGLE_ROUTES_API_URL
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline",
        }
        body = {
            "origin": {
                "location": {
                    "latLng": {
                        "latitude": origin_lat,
                        "longitude": origin_lon,
                    }
                }
            },
            "destination": {
                "location": {
                    "latLng": {
                        "latitude": dest_lat,
                        "longitude": dest_lon,
                    }
                }
            },
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
        }

        try:
            resp = self.session.post(url, headers=headers, json=body, timeout=config.API_REQUEST_TIMEOUT_SEC)
            if resp.status_code == 200:
                data = resp.json()
                routes = data.get("routes", [])
                if routes:
                    route = routes[0]
                    distance_m = float(route.get("distanceMeters", 0.0))
                    duration_raw = route.get("duration", "0s")
                    if isinstance(duration_raw, str):
                        duration_s = float(duration_raw.rstrip("s"))
                    else:
                        duration_s = float(duration_raw)
                    encoded_poly = route.get("polyline", {}).get("encodedPolyline", "")
                    coords = decode_google_polyline(encoded_poly)
                    if len(coords) >= 2:
                        return {
                            "coordinates": coords,
                            "total_distance_m": distance_m,
                            "total_duration_s": duration_s,
                            "provider": "google_routes_v2",
                        }
            else:
                logger.warning("Google Routes API HTTP %d: %s; falling back to keyless", resp.status_code, resp.text)
        except Exception as e:
            logger.warning("Google Routes API error: %s; falling back to keyless", e)

        # Fallback to keyless
        return self.keyless_fallback.get_route(origin_lon, origin_lat, dest_lon, dest_lat)

    def get_elevations(self, coordinates: list[list[float]]) -> list[float]:
        """Fetch terrain elevations via Google Elevation API with batched locations."""
        if not coordinates:
            return []

        elevations: list[float] = []
        batch_size = 400

        for i in range(0, len(coordinates), batch_size):
            batch = coordinates[i : i + batch_size]
            loc_str = "|".join([f"{pt[1]:.6f},{pt[0]:.6f}" for pt in batch])

            try:
                resp = self.session.get(
                    config.GOOGLE_ELEVATION_API_URL,
                    params={"locations": loc_str, "key": self.api_key},
                    timeout=config.API_REQUEST_TIMEOUT_SEC,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    status = data.get("status", "")
                    if status == "OK":
                        results = data.get("results", [])
                        if len(results) == len(batch):
                            elevations.extend([float(r.get("elevation", 0.0)) for r in results])
                            continue
            except Exception as e:
                logger.warning("Google Elevation API batch failed: %s; falling back to keyless for batch", e)

            # Fallback for this batch to keyless
            fallback_elev = self.keyless_fallback.get_elevations(batch)
            elevations.extend(fallback_elev)

        return elevations


# Singleton runtime instance and dynamic switcher
_runtime_provider: BaseDataProvider | None = None


def set_runtime_provider(provider_name: str, google_api_key: str | None = None) -> BaseDataProvider:
    """Dynamically set the active data provider at runtime."""
    global _runtime_provider
    p_name = provider_name.lower().strip()
    if p_name == "google":
        key = (google_api_key or config.GOOGLE_MAPS_API_KEY).strip()
        if key:
            config.GOOGLE_MAPS_API_KEY = key
            config.DATA_PROVIDER = "google"
            _runtime_provider = GoogleProvider(api_key=key)
            logger.info("Switched runtime provider to Google Maps Platform")
            return _runtime_provider
    elif p_name == "ors":
        if config.ORS_API_KEY:
            config.DATA_PROVIDER = "ors"
            _runtime_provider = ORSProvider(api_key=config.ORS_API_KEY)
            logger.info("Switched runtime provider to OpenRouteService")
            return _runtime_provider

    config.DATA_PROVIDER = "free_keyless"
    _runtime_provider = FreeKeylessProvider()
    logger.info("Switched runtime provider to Free Keyless Open APIs")
    return _runtime_provider


def get_data_provider() -> BaseDataProvider:
    """Factory creating the configured provider based on config.DATA_PROVIDER."""
    global _runtime_provider
    if _runtime_provider is not None:
        return _runtime_provider

    provider_name = config.DATA_PROVIDER.lower().strip()

    if provider_name == "ors" and config.ORS_API_KEY:
        logger.info("Initializing OpenRouteService Provider (ORS)")
        _runtime_provider = ORSProvider(api_key=config.ORS_API_KEY)
    elif provider_name == "google" and config.GOOGLE_MAPS_API_KEY:
        logger.info("Initializing Google Maps Provider (Routes API v2 + Elevation API)")
        _runtime_provider = GoogleProvider(api_key=config.GOOGLE_MAPS_API_KEY)
    else:
        logger.info("Initializing Default Keyless Provider (Photon + OSRM + Open-Meteo)")
        _runtime_provider = FreeKeylessProvider()

    return _runtime_provider
