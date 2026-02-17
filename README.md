# Application d'Analyse de Données de Match

Une application Flask complète pour l'analyse et la visualisation de données de match de football, incluant le suivi des joueurs, l'analyse des positions, les statistiques de vitesse et bien plus.

## Fonctionnalités principales

- **Analyse des joueurs** : Statistiques détaillées par joueur (distance parcourue, vitesse max, etc.)
- **Suivi du mouvement** : Tracking complet des positions des joueurs durant le match
- **Analyse des postes** : Classification et comparaison des postes des joueurs
- **Distribution de vitesse** : Analyse des profils de vitesse par joueur
- **Anonymisation** : Protection des noms de joueurs avec système d'anonymisation des données
- **Extraction PDF** : Parsing automatique des alignements depuis les PDF de match
- **Système de cache** : Mise en cache intelligente pour optimiser les performances
- **Gestion des buts** : Suivi des scoreurs et des minutes de but via CSV

## Prérequis

- Python 3.7+
- Flask
- pandas
- pdfplumber
- gunicorn

## Installation

### 1. Cloner le repository
```bash
git clone <votre-url-repo>
cd Appli
```

### 2. Installer les dépendances
```bash
pip install -r requirements.txt
```

### 3. Structure des données

```
datas/
├── data/
│   └── game/              # Fichiers de données de match (CSV)
```

Les fichiers doivent être organisés par match dans le dossier `datas/data/game/`.

## Utilisation

### Mode développement
```bash
python app.py
```

L'application démarre sur `http://localhost:5000`

### Mode production
```bash
gunicorn app:app
```

## API Endpoints

### Pages principales
- `GET /` - Page d'accueil
- `GET /joueur` - Analyse d'un joueur
- `GET /poste` - Analyse des postes
- `GET /moments` - Moments clés du match

### API REST

#### Matchs
- `GET /api/matches` - Liste tous les matchs disponibles

#### Joueurs
- `GET /api/players?match=<match_name>` - Liste les joueurs d'un match
- `GET /api/player_stats?match=<match>&player=<player>` - Statistiques détaillées d'un joueur
- `GET /api/speed_distribution?match=<match>&player=<player>` - Distribution de vitesse

#### Positions et Tracking
- `GET /api/points_halves?match=<match>&player=<player>` - Points de position par mi-temps
- `GET /api/match_tracking?match=<match>&player=<player>` - Données complètes de suivi
- `GET /api/match_time_info?match=<match>` - Informations temporelles du match

#### Postes
- `GET /api/postes?match=<match>` - Postes du match
- `GET /api/poste_occurrences?match=<match>&poste=<poste>` - Occurrences d'un poste
- `GET /api/poste_compare?poste=<poste>` - Comparaison des joueurs pour un poste

#### Buts
- `GET /api/match_goals?match=<match>` - Buts du match

#### Cache et Indexation
- `GET /api/build_all_cache` - Construit tous les caches
- `GET /api/build_poste_index` - Construit l'index des postes
- `GET /api/build_tracking_cache` - Construit le cache de suivi

## Structure du projet

```
Appli/
├── app.py                        # Application Flask principale
├── requirements.txt              # Dépendances Python
├── Goals_Goalscorers_and_Minutes.csv  # Données des buts
├── cache_positions/              # Cache des positions de joueurs
├── cache_stats/                  # Cache des statistiques
├── cache_tracking/               # Cache du suivi des joueurs
├── datas/                        # Données de match (CSV)
└── static/                       # Fichiers statiques (HTML, CSS, JS)
```

## Configuration

### Variables d'environnement

```bash
DATA_ROOT           # Dossier racine des données (par défaut: datas/data)
```

### Paramètres applicatifs

- `SPEED_SMOOTH_S` - Fenêtre de lissage pour la vitesse (secondes)
- `MAX_SPEED_MS` - Vitesse maximale plausible (m/s)

## Sécurité des données

- **Anonymisation des joueurs** : Les noms réels sont convertis en pseudonymes générés de manière déterministe
- **Stockage sécurisé** : Les mappages réels/anonymes sont stockés séparément
- **Extraction PDF** : Les données sont extraites des alignements officiels

## Format des données

### Fichiers CSV de joueur
Format attendu : `match_date/player_sensor_id.csv`

```csv
timestamp,x,y,z
2020-01-01T00:00:00Z,52.5,34.5,1.8
...
```

### Fichiers de résultats (Goals_Goalscorers_and_Minutes.csv)
```csv
Date;Scorer;Minute
01/02/2020;Alves L.;45
...
```

## Développement

### Ajouter une nouvelle API endpoint

```python
@app.get("/api/custom_endpoint")
def custom_endpoint():
    match = request.args.get('match', '')
    # Votre logique ici
    return jsonify({'result': data})
```

### Ajouter un nouveau cache

1. Créer un dossier dans le répertoire approprié
2. Implémenter les fonctions de chargement/sauvegarde
3. Ajouter un endpoint de construction du cache

## Licence

À définir selon vos besoins

## Contribution

Ce projet a été développé dans le cadre du projet transversal IEAP avec Frank Imbach.

## Support

Pour toute question ou problème, veuillez créer une issue sur le repository.
