# Journal des versions

## 0.8.2

- **Compatibilité Home Assistant 2027.1** : plus d'avertissement de dépréciation des constantes `ATTR_HVAC_MODE` et `ATTR_TEMPERATURE` au démarrage (retrait prévu en 2028.2).

## 0.8.1

- **Home Assistant 2027** : le thermostat utilise les nouveaux noms de températures ; les anciens disparaissent en 2027.11. Il marche toujours sur les versions précédentes.
- **Reconfigurer** : l'intégration ne se recharge plus deux fois de suite après la modification.

## 0.8.0

- **Carte Lovelace dédiée `custom:heating-vest-card`**, chargée automatiquement : température, niveaux, minuterie, boost, batterie et temps de chauffe du jour.
- **Nouveau capteur « Autonomie estimée »** : temps de chauffe restant au niveau actuel, et pour chaque niveau en attribut.

## 0.7.0

- **Thermostat** : une entité climat pour piloter le gilet comme un chauffage.
- **Bouton « Boost »** (60 °C pendant 15 min) et bouton **« Réinitialiser la batterie »**.
- **Capteurs** « Batterie estimée » et « Statut de la dernière commande ».
- Nom du gilet au choix, et **reconfigurer** sans supprimer l'intégration.
- **Réparation** si l'action ESPHome d'émission n'est plus disponible ; configuration ESPHome mise à jour.
- La dernière annonce Bluetooth est prise en compte au démarrage, même juste après le démarrage de la machine.
- Icônes pour toutes les entités, textes français et anglais complets.

## 0.6.0

- **Reconfigurer** : change l'adresse Bluetooth (gilet remplacé) sans perdre les entités, l'historique ni les automatisations.

## 0.5.1

- Nouveaux blueprints **Préchauffage avant le départ** et **Limite de chauffe par jour**.
- Logo aux noms de fichiers attendus par Home Assistant.

## 0.5.0

- Capteur **Temps de chauffe aujourd'hui** (remis à zéro à minuit, conservé au redémarrage).
- Blueprint **Mode tournée** : chauffe au départ du scooter, arrêt au retour.

## 0.4.4

- Le gilet ne passe plus « hors de portée » quand son état ne change pas.

## 0.4.3

- Icônes qui suivent l'état : flamme allumée/éteinte, thermomètre selon le niveau,
  Bluetooth connecté ou non pour « À portée ».

## 0.4.2

- Le capteur « Dernière annonce » se souvient de sa valeur après un redémarrage de Home Assistant.
- Carte de tableau de bord prête à l'emploi et blueprint « Niveau automatique selon la température ».

## 0.4.1

- Configuration : l'adresse MAC et l'action ESPHome sont vérifiées à la saisie
  (plus d'intégration qui refuse de démarrer à cause d'une faute de frappe).
- Messages d'erreur de l'émetteur ESPHome traduits.
- Actions GitHub à jour.

## 0.4.0

- Capteur binaire **À portée** (toujours disponible).
- Diagnostics téléchargeables.
- Lint ruff dans la CI, release GitHub automatique sur tag `vX.Y.Z`, Dependabot.

## 0.3.0
- Les entités passent indisponibles quand le gilet n'émet plus (auparavant l'état restait figé).
- Erreur affichée dans Home Assistant si le gilet est hors de portée ou ne confirme pas une commande.
- Commandes envoyées une par une (plus de mélange entre deux commandes rapprochées).
- Nouveaux capteurs de diagnostic : force du signal et dernière annonce.
- `integration_type: device`, `strings.json`, CI (hassfest, HACS, tests).
