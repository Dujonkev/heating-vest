<p align="center"><img src="logo.png" width="800" alt="Gilet chauffant pour Home Assistant"></p>

# Gilet chauffant (HEATING VEST) pour Home Assistant

Intégration Home Assistant **locale** pour les gilets chauffants Bluetooth pilotés par l'appli Android
**HEATING VEST** (Kangerjian Intelligent Technology, `com.geecare.hotvest`).

**Modèle testé :** [POSUGEAR Gilet Chauffant avec Commande APP pour Homme (12 V, 12000 mAh) sur Amazon](https://www.amazon.fr/dp/B0D9LDTLJR).
D'autres gilets pilotés par l'appli HEATING VEST devraient fonctionner aussi.

> ⚠️ Projet expérimental, non affilié au fabricant. Utilisation à vos risques : c'est un appareil chauffant.

## Fonctionnement

Le gilet n'accepte aucune connexion Bluetooth : il **diffuse son état** dans ses annonces BLE (nom `ves…`)
et **écoute les annonces** du téléphone. L'intégration fait exactement pareil :

- **lecture de l'état** : en passif, via le Bluetooth de Home Assistant (adaptateur local ou proxy ESPHome) ;
- **envoi des commandes** : via un **ESP32 dédié sous ESPHome** qui diffuse l'annonce
  (firmware fourni dans [`esphome/gilet-chauffant-ble.yaml`](esphome/gilet-chauffant-ble.yaml)).

Chaque commande est répétée (jusqu'à 3 fois) tant que le gilet ne confirme pas le changement.
Si le gilet ne confirme toujours pas, ou s'il est hors de portée, Home Assistant affiche une **erreur
explicite** dans l'interface (au lieu d'échouer en silence). Les commandes rapprochées
(ex. « allumer » puis « niveau 3 ») sont envoyées **l'une après l'autre**.

Sans annonce du gilet pendant 90 s (gilet éteint ou trop loin), les entités passent
**indisponibles** ; elles reviennent dès la prochaine annonce.

> ℹ️ Un repli « adaptateur Bluetooth local » (BlueZ) existe si le champ *Action ESPHome* est laissé vide,
> mais il est **déconseillé** : sur certains serveurs il a déstabilisé la pile Bluetooth de Home Assistant.

## Entités

| Entité | Rôle |
|---|---|
| `switch` Chauffage | Marche / arrêt |
| `select` Niveau | 1 (40 °C), 2 (50 °C), 3 (60 °C) |
| `number` Minuterie | Arrêt automatique (0–120 min) |
| `sensor` Température de consigne | Consigne actuelle |
| `sensor` Temps restant | Temps restant de la minuterie |
| `sensor` Temps de chauffe aujourd'hui | Minutes de chauffe depuis minuit (historique jour par jour dans les statistiques) |
| `sensor` Force du signal *(diagnostic)* | RSSI de la dernière annonce reçue (dBm), rafraîchi toutes les 30 s |
| `sensor` Dernière annonce *(diagnostic)* | Heure de la dernière annonce reçue (reste visible hors de portée) |
| `binary_sensor` À portée *(diagnostic)* | Allumé tant que le gilet est entendu ; toujours disponible, idéal pour une automatisation « gilet hors de portée » |

Les diagnostics (**⋮ → Télécharger les diagnostics**) donnent l'état décodé, le RSSI,
le mode d'envoi (proxy ESPHome ou BlueZ) et la dernière annonce, adresse masquée.

## Installation

### 1. L'ESP32 émetteur (ESPHome)
1. Dans le tableau de bord ESPHome, créez un appareil à partir de
   [`esphome/gilet-chauffant-ble.yaml`](esphome/gilet-chauffant-ble.yaml)
   (secrets nécessaires : voir [`esphome/secrets.example.yaml`](esphome/secrets.example.yaml)).
2. Flashez un ESP32 (classique, type `esp32dev`) et placez-le près de l'endroit où vous portez le gilet.
3. Ajoutez l'appareil ESPHome dans Home Assistant (il est découvert automatiquement). L'action
   `esphome.gilet_chauffant_ble_send_adv` doit alors apparaître dans *Outils de développement → Actions*.

> Utilisez un ESP32 **dédié** : un proxy Bluetooth qui scanne en continu émet mal en parallèle.

### 2. L'intégration
**HACS (recommandé)** : dans HACS → **Intégrations**, recherchez **Gilet chauffant (HEATING VEST)**,
ouvrez sa fiche, puis installez l'intégration. Redémarrez Home Assistant.

**HACS (dépôt personnalisé)** : si l'intégration n'apparaît pas encore dans la recherche HACS, ou pour
installer une version qui n'est pas encore publiée, allez dans HACS → ⋮ → *Dépôts personnalisés* →
`https://github.com/Dujonkev/heating-vest`, catégorie **Intégration**, puis installez
**Gilet chauffant (HEATING VEST)**.

**Manuelle** : copiez `custom_components/heating_vest` dans `config/custom_components/` puis redémarrez.

Ensuite : *Paramètres → Appareils et services → Ajouter une intégration → Gilet chauffant*
(le gilet allumé est aussi découvert automatiquement). Le champ **Action ESPHome** vaut par défaut
`esphome.gilet_chauffant_ble_send_adv` ; il est modifiable plus tard dans les options de l'intégration.

## 🎨 Carte prête à l'emploi

Uniquement des cartes natives de Home Assistant : rien à installer. Tableau de bord →
✏️ **Modifier** → **+ Ajouter une carte** → **Manuel**, puis colle le YAML ci-dessous
(aussi dans [`examples/carte-dashboard.yaml`](examples/carte-dashboard.yaml)).

<details>
<summary>Afficher le YAML de la carte</summary>

```yaml
# Carte « Gilet chauffant » prête à l'emploi (cartes natives de Home Assistant uniquement).
# Niveaux : 1 = 40 °C, 2 = 50 °C, 3 = 60 °C.
type: vertical-stack
cards:
  - type: heading
    heading: Gilet chauffant
    icon: mdi:heat-wave
    badges:
      - type: entity
        entity: binary_sensor.gilet_chauffant_a_portee
        show_state: true
  - type: tile
    entity: switch.gilet_chauffant_chauffage
    name: Chauffage
    state_content:
      - state
      - last_changed
    features:
      - type: toggle
  - type: tile
    entity: select.gilet_chauffant_niveau
    name: Niveau
    features:
      - type: select-options
  - type: tile
    entity: number.gilet_chauffant_minuterie
    name: Minuterie
    features:
      - type: numeric-input
        style: slider
  - type: glance
    entities:
      - entity: sensor.gilet_chauffant_temperature_de_consigne
        name: Consigne
      - entity: sensor.gilet_chauffant_temps_restant
        name: Reste
      - entity: sensor.gilet_chauffant_derniere_annonce
        name: Vu
```

</details>

## 🤖 Blueprint : Niveau automatique selon la température

[![Importer le blueprint dans Home Assistant](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fchauffe_auto.yaml)

Quand tu allumes le gilet, lance la chauffe au bon niveau d'après la température extérieure, avec arrêt automatique. Clique sur le bouton, puis **Paramètres → Automatisations
et scènes → Blueprints → Niveau automatique selon la température** pour créer l'automatisation.
Fichier : [`blueprints/automation/heating_vest/chauffe_auto.yaml`](blueprints/automation/heating_vest/chauffe_auto.yaml).

## 🛵 Blueprint : Mode tournée (scooter)

[![Importer le blueprint dans Home Assistant](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Ftournee_scooter.yaml)

Le gilet chauffe dès que le scooter quitte la maison et s'éteint 2 minutes après son retour.
Le niveau suit la température extérieure, et rien ne chauffe au-dessus du seuil « Pas de chauffe ».
Fichier : [`blueprints/automation/heating_vest/tournee_scooter.yaml`](blueprints/automation/heating_vest/tournee_scooter.yaml).

## ⏰ Blueprint : Préchauffage avant le départ

[![Importer le blueprint dans Home Assistant](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fprechauffage.yaml)

Le gilet chauffe quelques minutes avant ton départ : heure de début de service, moins la durée
du trajet (ton capteur Waze par exemple), moins le temps de préchauffage.

## 🛡️ Blueprint : Limite de chauffe par jour

[![Importer le blueprint dans Home Assistant](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fsecurite.yaml)

Coupe le gilet et te prévient au-delà de X heures de chauffe dans la journée.

## Protocole (rétro-ingénierie)

Commande diffusée par le téléphone (annonce brute `04 09 'TSE' 11 07` + 16 octets) : UUID 128 bits dont les octets (little-endian) sont :

```
[MAC du gilet, 6 octets inversés][valeur u16][commande u16][séquence u16][01 00][EF BC]
```

| Commande | Valeur |
|---|---|
| `0x0001` consigne | température en °C (`0x28` = 40, `0x32` = 50, `0x3C` = 60) |
| `0x0002` minuterie | durée en secondes |
| `0x0003` alimentation | `0x97` marche, `0x99` arrêt |

État diffusé par le gilet (UUID 128 bits, octets LE) :

```
EE BC 35 00 0A .. .. .. [restant u16 s][minuterie active][marche][..][niveau][température][..]
```

## Développement

```bash
pip install -r requirements_test.txt
pytest
```

Les tests simulent les annonces du gilet et l'émetteur ESPHome ; ils sont lancés par GitHub Actions
avec hassfest et la validation HACS.

## Nouveautés

### 0.5.0

- Capteur **Temps de chauffe aujourd'hui** (remis à zéro à minuit, conservé au redémarrage).
- Blueprint **Mode tournée** : chauffe au départ du scooter, arrêt au retour.

### 0.4.3

- Icônes qui suivent l'état : flamme allumée/éteinte, thermomètre selon le niveau,
  Bluetooth connecté ou non pour « À portée ».

### 0.4.2

- Le capteur « Dernière annonce » se souvient de sa valeur après un redémarrage de Home Assistant.
- Carte de tableau de bord prête à l'emploi et blueprint « Niveau automatique selon la température ».

### 0.4.1

- Configuration : l'adresse MAC et l'action ESPHome sont vérifiées à la saisie
  (plus d'intégration qui refuse de démarrer à cause d'une faute de frappe).
- Messages d'erreur de l'émetteur ESPHome traduits.
- Actions GitHub à jour.

### 0.4.0

- Capteur binaire **À portée** (toujours disponible).
- Diagnostics téléchargeables.
- Lint ruff dans la CI, release GitHub automatique sur tag `vX.Y.Z`, Dependabot.

### 0.3.0
- Les entités passent indisponibles quand le gilet n'émet plus (auparavant l'état restait figé).
- Erreur affichée dans Home Assistant si le gilet est hors de portée ou ne confirme pas une commande.
- Commandes envoyées une par une (plus de mélange entre deux commandes rapprochées).
- Nouveaux capteurs de diagnostic : force du signal et dernière annonce.
- `integration_type: device`, `strings.json`, CI (hassfest, HACS, tests).

## Licence

MIT
