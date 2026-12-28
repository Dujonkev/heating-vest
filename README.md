<p align="center"><img src="logo.png" width="800" alt="Gilet chauffant pour Home Assistant"></p>

<h1 align="center">🔥 Gilet chauffant (HEATING VEST) pour Home Assistant</h1>

<p align="center">
  <b>Ton gilet chauffant Bluetooth piloté en local depuis Home Assistant.</b><br>
  Marche/arrêt, niveau, minuterie, chauffe automatique selon la météo, au départ du scooter ou avant le service.
</p>

<p align="center">
  <a href="https://github.com/Dujonkev/heating-vest/releases/latest"><img src="https://img.shields.io/github/v/release/Dujonkev/heating-vest?label=version" alt="Dernière version"></a>
  <img src="https://img.shields.io/badge/Marketplace-officiel-41BDF5.svg" alt="Dans le Marketplace officiel">
  <img src="https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue.svg" alt="Home Assistant 2024.12+">
  <a href="https://github.com/Dujonkev/heating-vest/actions/workflows/validate.yaml"><img src="https://github.com/Dujonkev/heating-vest/actions/workflows/validate.yaml/badge.svg" alt="Validation"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Dujonkev/heating-vest" alt="Licence MIT"></a>
  <a href="https://forum.hacf.fr/t/86349"><img src="https://img.shields.io/badge/forum-HACF-18BCF2" alt="Sujet sur le forum HACF"></a>
  <a href="https://buymeacoffee.com/mrdjango"><img src="https://img.shields.io/badge/M'offrir%20un%20caf%C3%A9-FF813F?logo=buymeacoffee&logoColor=white" alt="M'offrir un café"></a>
</p>

Intégration **100 % locale** pour les gilets chauffants Bluetooth pilotés par l'appli Android **HEATING VEST** (Kangerjian Intelligent Technology, `com.geecare.hotvest`).

**Modèle testé :** [POSUGEAR gilet chauffant avec commande APP pour homme (12 V, 12000 mAh)](https://www.amazon.fr/dp/B0D9LDTLJR). Les autres gilets pilotés par l'appli HEATING VEST devraient fonctionner aussi.

> [!WARNING]
> Projet expérimental, non affilié au fabricant. C'est un appareil chauffant : utilisez-le avec prudence et à vos risques. Le blueprint [Limite de chauffe par jour](#-blueprints) est conseillé.


<p align="center"><img src="docs/apercu.png" alt="Aperçu" width="900"></p>

## Sommaire

- [Ce qu'il faut](#-ce-quil-faut)
- [Installation en 3 étapes](#-installation-en-3-étapes)
- [Entités](#-entités)
- [Carte prête à l'emploi](#-carte-prête-à-lemploi)
- [Blueprints](#-blueprints)
- [Comment ça marche](#️-comment-ça-marche)
- [Dépannage](#-dépannage)
- [Protocole et développement](#-protocole-et-développement)

## 🧰 Ce qu'il faut

- Home Assistant **2024.12 ou ultérieur** avec le Bluetooth (adaptateur local ou proxy Bluetooth ESPHome) à portée du gilet, pour **lire** son état.
- Un **ESP32 dédié** sous ESPHome (`esp32dev` classique, quelques euros) pour **envoyer** les commandes. Le firmware est fourni.

## 🚀 Installation en 3 étapes

### 1. Flasher l'ESP32 émetteur

1. Dans ESPHome, créez un appareil à partir de [`esphome/gilet-chauffant-ble.yaml`](esphome/gilet-chauffant-ble.yaml) (secrets : voir [`esphome/secrets.example.yaml`](esphome/secrets.example.yaml)).
2. Flashez l'ESP32 et placez-le près de l'endroit où vous portez le gilet.
3. Ajoutez l'appareil ESPHome dans Home Assistant (découvert automatiquement). L'action `esphome.gilet_chauffant_ble_send_adv` apparaît dans **Outils de développement → Actions**.

> [!TIP]
> Utilisez un ESP32 **dédié** : un proxy Bluetooth qui scanne en continu émet mal en parallèle.

### 2. Installer l'intégration

L'intégration est disponible **directement dans le Marketplace** :

Recherchez **Gilet chauffant (HEATING VEST)** dans **Paramètres → Marketplace**, installez-le, puis redémarrez Home Assistant.

<details>
<summary>Autres méthodes</summary>

- **Par lien** (pour une version pas encore publiée) : **Paramètres → Marketplace → Ajouter grâce à un lien** → collez `https://github.com/Dujonkev/heating-vest` → **Ajouter**.
- **Manuelle** : copiez `custom_components/heating_vest` dans `config/custom_components/` puis redémarrez.
</details>

### 3. Ajouter le gilet

Allumez le gilet : il est **découvert automatiquement**. Sinon :

[![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=heating_vest)

Le champ **Action ESPHome** vaut par défaut `esphome.gilet_chauffant_ble_send_adv`; il reste modifiable dans les options (avec la capacité de votre batterie externe en Wh) ou via **Reconfigurer**. Un nom personnalisé peut être défini à l'ajout pour gérer plusieurs gilets. L'adresse MAC et l'action sont vérifiées à la saisie.

## 🧩 Entités

| Entité | Rôle |
|---|---|
| `climate` **Thermostat** | Contrôle natif (Off / Chauffe, 40/50/60 °C, préréglages Bas / Moyen / Fort) compatible carte Thermostat, Assist et HomeKit |
| `switch` **Chauffage** | Marche / arrêt |
| `select` **Niveau** | 1 (40 °C), 2 (50 °C), 3 (60 °C) |
| `number` **Minuterie** | Arrêt automatique (0–120 min) |
| `button` **Boost (60 °C / 15 min)** | Préchauffage rapide en 1 clic (niveau 3 pendant 15 min) |
| `button` **Réinitialiser la batterie** *(config)* | Remet la batterie estimée à 100 % après recharge de la power bank |
| `sensor` **Température de consigne** | Consigne actuelle |
| `sensor` **Temps restant** | Temps restant de la minuterie |
| `sensor` **Temps de chauffe aujourd'hui** | Minutes de chauffe depuis minuit (historique jour par jour dans les statistiques) |
| `sensor` **Batterie estimée** | Autonomie restante estimée (%) selon la capacité Wh configurée et la puissance par niveau |
| `sensor` **Autonomie estimée** | Minutes de chauffe restantes au niveau actuel ; `level_1_min` à `level_3_min` en attributs |
| `binary_sensor` **À portée** *(diagnostic)* | Allumé tant que le gilet est entendu; toujours disponible, idéal pour une automatisation « gilet hors de portée » |
| `sensor` **Force du signal** *(diagnostic)* | RSSI de la dernière annonce (dBm), rafraîchi toutes les 30 s |
| `sensor` **Dernière annonce** *(diagnostic)* | Heure de la dernière annonce reçue (reste visible hors de portée) |
| `sensor` **Statut dernière commande** *(diagnostic)* | Résultat de la dernière commande (`ok`, `out_of_range`, `timeout`, `error`) |

Les icônes suivent l'état : flamme allumée ou éteinte, thermomètre selon le niveau, Bluetooth connecté ou non.

## 🃏 Carte dédiée (`custom:heating-vest-card`)

<p align="center"><img src="docs/carte.png" alt="Carte Gilet chauffant, thèmes clair et sombre" width="720"></p>

Température, niveaux, minuterie, boost, batterie estimée et **autonomie restante** au niveau actuel.

La carte est fournie et chargée automatiquement par l'intégration. Tableau de bord → **Modifier** → **+ Ajouter une carte** → cherche « Gilet chauffant », ou en YAML :

```yaml
type: custom:heating-vest-card
```

Elle retrouve les entités toute seule. Avec plusieurs appareils, choisis le bon dans l'éditeur de la carte.

## 🎨 Carte prête à l'emploi

Uniquement des cartes natives : **Tableau de bord → ✏️ Modifier → + Ajouter une carte → Manuel**, puis collez le YAML (aussi dans [`examples/carte-dashboard.yaml`](examples/carte-dashboard.yaml)).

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

**Version téléphone** : grosses tuiles faciles à toucher, même avec des gants (chauffage, niveau 1-2-3, portée, temps restant). YAML : [`examples/carte-telephone.yaml`](examples/carte-telephone.yaml).

## 🤖 Blueprints

| Blueprint | Rôle | Import |
| --- | --- | --- |
| 🌡️ **Niveau automatique selon la température** | Quand tu allumes le gilet, il chauffe au bon niveau d'après la température extérieure, avec arrêt automatique | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fchauffe_auto.yaml) |
| 🛵 **Mode tournée (scooter)** | Chauffe dès que le scooter quitte la maison, s'éteint 2 min après son retour; niveau selon la température, rien au-dessus du seuil « Pas de chauffe » | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Ftournee_scooter.yaml) |
| ⏰ **Préchauffage avant le départ** | Chauffe avant ton départ : début de service − durée du trajet (capteur Waze par exemple) − temps de préchauffage | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fprechauffage.yaml) |
| 🛡️ **Limite de chauffe par jour** | Coupe le gilet et te prévient au-delà de X heures de chauffe dans la journée | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fsecurite.yaml) |
| 📵 **Gilet perdu pendant la chauffe** | Prévient quand le gilet devient injoignable alors qu'il chauffait (batterie vide, éteint ou hors de portée), avec arrêt automatique optionnel au retour | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fheating-vest%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fheating_vest%2Fhors_de_portee.yaml) |

Après l'import : **Paramètres → Automatisations et scènes → Blueprints**, puis créez l'automatisation.

## ⚙️ Comment ça marche

Le gilet n'accepte **aucune connexion** Bluetooth : il **diffuse son état** dans ses annonces BLE (nom `ves…`) et **écoute les annonces** du téléphone. L'intégration fait pareil :

```
              annonces BLE (état)                          annonces BLE (commandes)
  🔥 Gilet ──────────────────────▶ 🏠 Home Assistant ──▶ 📡 ESP32 ESPHome ──────────────────▶ 🔥 Gilet
                                   (adaptateur ou proxy)
```

- Chaque commande est répétée (jusqu'à 3 fois) avec confirmation événementielle instantanée dès réception de l'annonce du gilet.
- Sans confirmation, ou hors de portée, Home Assistant affiche une **erreur explicite** (et met à jour le capteur **Statut dernière commande**) au lieu d'échouer en silence.
- Si l'action ESPHome configurée disparaît (ESP32 hors ligne ou renommé), une alerte **Réparations** (Repairs) est créée automatiquement et effacée dès son retour.
- Les commandes rapprochées (« allumer » puis « niveau 3 ») sont envoyées **l'une après l'autre**.
- Sans annonce pendant 90 s (gilet éteint ou trop loin), les entités deviennent **indisponibles**, puis reviennent dès la prochaine annonce.

> [!NOTE]
> Un repli « adaptateur Bluetooth local » (BlueZ) est utilisé si le champ *Action ESPHome* est vide, mais il est **déconseillé** : sur certains serveurs, il a déstabilisé la pile Bluetooth de Home Assistant.

## 🩺 Dépannage

<details>
<summary>Le gilet ne réagit pas aux commandes</summary>

Vérifiez que l'action `esphome.gilet_chauffant_ble_send_adv` existe (**Outils de développement → Actions**), que l'ESP32 est en ligne et proche du gilet, et que c'est un ESP32 **dédié** (pas un proxy Bluetooth).
</details>

<details>
<summary>Les entités sont indisponibles</summary>

Le gilet n'a pas été entendu depuis 90 s : il est éteint, hors de portée, ou aucun adaptateur / proxy Bluetooth n'est assez proche. Regardez **Force du signal** et **Dernière annonce**.
</details>

<details>
<summary>Télécharger les diagnostics</summary>

**⋮ → Télécharger les diagnostics** sur l'intégration : état décodé, RSSI, mode d'envoi (proxy ESPHome ou BlueZ) et dernière annonce, adresse masquée. Joignez-les à une [issue](https://github.com/Dujonkev/heating-vest/issues).
</details>

## 🔬 Protocole et développement

<details>
<summary>Protocole (rétro-ingénierie)</summary>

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
</details>

```bash
pip install -r requirements_test.txt
pytest
```

Les tests simulent les annonces du gilet et l'émetteur ESPHome; GitHub Actions les lance avec Ruff, hassfest et la validation HACS. Historique des versions : [CHANGELOG.md](CHANGELOG.md).

## 📄 Licence

Distribué sous licence [MIT](LICENSE).
