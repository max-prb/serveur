# Guide des applications du serveur

AdGuard Home · Jellyfin · Navidrome · Immich · Vaultwarden

## Avant tout

- **Tailscale doit être allumé** sur l'appareil (PC, téléphone, tablette, TV Android). Sans Tailscale, les applications sont injoignables : c'est voulu, personne d'autre ne peut y accéder.
- Tout se gère dans le **tableau de bord > Applications** : Ouvrir, Démarrer, Arrêter. Si une application ne répond pas, regarde son **Journal** dans **Services**.
- **Mettre à jour une application** (elle télécharge la dernière version et redémarre) :
  ```bash
  sudo bash ~/serveur/apps/install.sh jellyfin
  ```
  Remplace `jellyfin` par `navidrome`, `immich`, `vaultwarden` ou `adguard`.

| Application | Adresse |
|---|---|
| AdGuard Home | https://homelab.tail3c5dc9.ts.net:3001 |
| Jellyfin | https://homelab.tail3c5dc9.ts.net:8920 |
| Navidrome | https://homelab.tail3c5dc9.ts.net:4534 |
| Immich | https://homelab.tail3c5dc9.ts.net:2284 |
| Vaultwarden | https://homelab.tail3c5dc9.ts.net:8223 |

---

## 1. AdGuard Home : bloquer les pubs partout

Il bloque les pubs, les traqueurs et les sites malveillants sur tous tes appareils connectés à Tailscale, même hors de chez toi (dans les applis aussi, pas seulement dans le navigateur).

### Première configuration (5 minutes)

1. Ouvre **https://homelab.tail3c5dc9.ts.net:3001** et clique sur **C'est parti**.
2. **Interface web d'administration** : laisse « Toutes les interfaces », mais **change le port 80 en `3000`**. C'est important : l'adresse en https passe par le port 3000.
3. **Serveur DNS** : choisis l'interface **tailscale0** (adresse `100.88.98.69`), port `53`.
   - Si l'assistant affiche une erreur avec « Toutes les interfaces », c'est normal : choisis bien tailscale0.
4. Crée ton **nom d'utilisateur et ton mot de passe** AdGuard.
5. Clique jusqu'à la fin, puis rouvre **https://homelab.tail3c5dc9.ts.net:3001** et connecte-toi.

### Faire passer tes appareils par AdGuard

1. Va sur **login.tailscale.com**, puis l'onglet **DNS**.
2. Dans **Nameservers**, clique sur **Add nameserver**, puis **Custom**, et tape `100.88.98.69`. Enregistre.
3. Active **Override DNS servers**.
4. Laisse **MagicDNS** activé (c'est lui qui fait marcher l'adresse homelab.tail3c5dc9.ts.net).

C'est tout : tous tes appareils avec Tailscale allumé sont protégés.

**Sur Android :** va dans Paramètres > Réseau > **DNS privé** et choisis **Désactivé** ou **Automatique**. Sinon, le téléphone contourne AdGuard.

**Vérifier que ça marche :** ouvre https://d3ward.github.io/toolz/adblock depuis ton téléphone. Le score doit être élevé. Dans AdGuard, la page **Tableau de bord** doit afficher des requêtes bloquées.

### Au quotidien

- **Bloquer plus** : va dans **Filtres > Listes de blocage DNS > Ajouter une liste de blocage > Choisir dans la liste**, et coche par exemple une liste **OISD**. N'en ajoute pas trop : plus il y a de listes, plus il y a de sites cassés par erreur.
- **Un site ne marche plus** : va dans le **Journal des requêtes**, cherche le site, puis clique sur **Débloquer**.
- **Bloquer un site exprès** (réseaux sociaux, par exemple) : va dans **Filtres > Services bloqués**.

### En cas de problème

**Plus d'internet sur tes appareils quand le serveur est éteint ou en veille :** c'est normal, ils ne trouvent plus AdGuard. Va sur login.tailscale.com > DNS et désactive **Override DNS servers** (ou éteins Tailscale sur l'appareil). Plus tard, AdGuard sera déplacé sur le portable portier, qui reste toujours allumé.

---

## 2. Jellyfin : tes films et séries

C'est ton propre « Netflix » : tu mets tes fichiers vidéo sur le serveur, et Jellyfin les affiche avec les affiches et les résumés, sur tous tes appareils. La RTX 4070 convertit les vidéos quand l'appareil ne sait pas les lire.

### Première configuration

1. Ouvre **https://homelab.tail3c5dc9.ts.net:8920**.
2. Choisis la langue **Français**, puis crée ton compte administrateur.
3. **Ajouter une médiathèque** (ce sont des chemins *dans* Jellyfin, tape-les comme ça) :
   | Type de contenu | Dossier |
   |---|---|
   | Films | `/media/films` |
   | Séries | `/media/series` |
   | Musique | `/media/musique` |

   Pour les métadonnées, choisis la langue **French** et le pays **Switzerland**.
4. **Accès à distance** : laisse coché. Termine l'assistant.

### Activer la carte graphique (important)

Va dans **menu ☰ > Tableau de bord > Lecture > Transcodage** et règle :
- **Accélération matérielle** : **NVIDIA NVENC**.
- Coche le **décodage matériel** pour : H264, HEVC, HEVC 10bit, VP9, VP9 10bit, AV1, AV1 10bit.
- Coche **Autoriser l'encodage au format HEVC**.
- Clique sur **Enregistrer** en bas de la page.

### Ajouter des films depuis ton PC Windows

1. Installe **WinSCP**, puis connecte-toi avec ces réglages :
   - Protocole : **SFTP**
   - Hôte : `homelab`
   - Utilisateur : `lucide`
   - Mot de passe : celui de ton compte du serveur (après « SSH par clé », section 15 : ta clé à la place du mot de passe)
2. Va dans `/srv/medias/films` (ou `series`, `musique`) et glisse tes fichiers.
3. Range-les comme ça, pour que Jellyfin trouve les bonnes affiches :
   ```
   films/Inception (2010)/Inception (2010).mkv
   series/Breaking Bad (2008)/Season 01/Breaking Bad S01E01.mkv
   ```
4. Dans Jellyfin, va dans **Tableau de bord > Médiathèques > Scanner toutes les médiathèques**. Jellyfin scanne aussi tout seul régulièrement.

### Regarder

- **Navigateur** : l'adresse ci-dessus.
- **Téléphone** : l'appli **Jellyfin** (Android, iPhone). Sur iPhone, l'appli **Swiftfin** est aussi très bien.
  - Adresse du serveur : `https://homelab.tail3c5dc9.ts.net:8920`
- **TV Android / Google TV** : installe **Tailscale** et **Jellyfin** sur la TV.
- Ta progression est synchronisée : tu commences sur la TV, tu continues sur le téléphone.

**Comptes pour ta famille :** va dans **Tableau de bord > Utilisateurs > +**. Ils auront aussi besoin de Tailscale, dans ton réseau.

---

## 3. Navidrome : ta musique, comme Spotify

C'est ton propre Spotify : ta musique est sur le serveur, et tu l'écoutes en streaming sur ton téléphone, avec playlists, pochettes, paroles et écoute hors ligne.

### Installer

```bash
sudo bash ~/serveur/apps/install.sh navidrome
```

### Première configuration

Ouvre **https://homelab.tail3c5dc9.ts.net:4534**. La première visite crée le **compte administrateur** : choisis un nom et un mot de passe.

### Ajouter ta musique

1. Avec **WinSCP**, glisse tes albums dans `/srv/medias/musique` (mêmes réglages que pour Jellyfin).
2. Range-les comme ça : `musique/Artiste/Album (Année)/01 - Titre.flac` (ou `.mp3`).
3. Navidrome scanne tout seul toutes les heures. Pour lancer le scan tout de suite : menu ⋮ en haut à droite > **Lancer le scan**.

**D'où vient la musique ?** De tes CD (que tu copies avec **Exact Audio Copy** sous Windows) ou de tes achats en téléchargement sans DRM : **Bandcamp**, **Qobuz**, **7digital**. Un album acheté une fois t'appartient pour toujours. Souvent, une partie de l'argent va directement à l'artiste.

### Écouter sur ton téléphone

Navidrome parle la langue « Subsonic » : beaucoup d'applis marchent avec. Les réglages sont toujours les mêmes :
- Serveur : `https://homelab.tail3c5dc9.ts.net:4534`
- Utilisateur et mot de passe : ceux de ton compte Navidrome

| Téléphone | Appli conseillée | Prix |
|---|---|---|
| Android | **Symfonium** (la plus agréable, proche de Spotify) | environ 5 CHF une fois, essai gratuit |
| Android | **Tempo** ou **Ultrasonic** | gratuites |
| iPhone | **Amperfy** | gratuite |
| iPhone | **Substreamer** ou **play:Sub** | gratuite / payante |

Pense à activer **le téléchargement hors ligne** des playlists dans l'appli : elles restent écoutables sans réseau, et même quand le serveur dort.

**Astuce :** Jellyfin sait aussi lire la musique (appli **Finamp**). Navidrome est simplement plus agréable pour la musique.

---

## 4. Immich : tes photos

C'est une alternative à Google Photos : tes photos de téléphone sont sauvegardées automatiquement sur le serveur. L'IA permet de chercher (« plage », « chien », « gâteau d'anniversaire ») et reconnaît les visages.

### Première configuration

1. Ouvre **https://homelab.tail3c5dc9.ts.net:2284** et clique sur **Commencer**.
2. Crée le compte administrateur (e-mail, mot de passe, nom). L'e-mail sert seulement d'identifiant : aucun mail n'est envoyé.
3. Suis les quelques écrans de réglages (thème, langue…). Les valeurs par défaut conviennent.

### Sauvegarde automatique du téléphone

1. Installe l'appli **Immich** (Android ou iPhone).
2. Adresse du serveur : `https://homelab.tail3c5dc9.ts.net:2284`. Connecte-toi.
3. Touche l'**icône nuage** en haut, puis choisis les albums à sauvegarder (« Récents » ou « Appareil photo »).
4. Active **la sauvegarde au premier plan** et **la sauvegarde en arrière-plan**.
5. La première sauvegarde peut prendre des heures. Laisse le téléphone branché, en Wi-Fi, avec l'appli ouverte.

**Sur iPhone :** iOS limite le travail en arrière-plan. Ouvre l'appli Immich de temps en temps pour qu'elle rattrape son retard.

### Importer des photos du PC

Sur le site, clique sur **Téléverser** (en haut à droite), puis glisse tes dossiers.

### Bon à savoir

- **La recherche par l'IA et les visages** tournent après l'import. Avec beaucoup de photos, il faut plusieurs heures. Tu peux suivre l'avancement dans **Administration > Tâches**.
- **Ce n'est pas encore une vraie sauvegarde.** Tes photos sont sur un seul disque, le SSD du serveur. **Ne supprime pas tes photos du téléphone ni de Google Photos** tant que le NAS (étape 4), avec ses copies de sécurité, n'est pas en place.
- Les photos sont rangées dans `/srv/immich/photos` sur le serveur.

---

## 5. Vaultwarden : tes mots de passe

C'est un gestionnaire de mots de passe compatible avec les applications **Bitwarden** (gratuites). Tous tes mots de passe sont chiffrés sur ton serveur, et remplis automatiquement sur ton téléphone et ton PC.

### Créer ton coffre

1. Ouvre **https://homelab.tail3c5dc9.ts.net:8223** et clique sur **Créer un compte**.
2. Choisis un **mot de passe principal** long, par exemple une phrase de 4 ou 5 mots.
   > ⚠️ **Il est impossible de le récupérer si tu l'oublies.** Personne, même pas toi en root sur le serveur, ne peut ouvrir le coffre sans lui. Écris-le sur papier et range-le chez toi.
3. Une fois ton compte créé, **ferme les inscriptions** pour que personne d'autre ne puisse en créer :
   ```bash
   sudo bash ~/serveur/apps/install.sh fermer-inscriptions
   ```

### Applications Bitwarden

1. Installe **Bitwarden** sur le téléphone, et l'**extension Bitwarden** dans ton navigateur (Chrome, Firefox, Edge).
2. Sur l'écran de connexion, touche **« Connexion sur : bitwarden.com »** et choisis **Auto-hébergé**.
3. URL du serveur : `https://homelab.tail3c5dc9.ts.net:8223`. Enregistre, puis connecte-toi.
4. **Remplissage automatique** :
   - **Android** : Paramètres > Mots de passe et comptes > Service de saisie automatique : **Bitwarden**.
   - **iPhone** : Réglages > Général > Remplissage auto et mots de passe : active **Bitwarden**.

### Importer tes mots de passe actuels

1. Exporte-les de ton navigateur :
   - **Chrome** : `chrome://password-manager/settings`, puis **Exporter les mots de passe**.
   - **Firefox** : `about:logins`, puis **⋯ > Exporter les identifiants**.
2. Sur le site de Vaultwarden, va dans **Outils > Importer des données**, choisis le format **Chrome (csv)** ou **Firefox (csv)**, puis importe le fichier.
3. **Supprime ensuite le fichier .csv** (et vide la corbeille) : il contient tous tes mots de passe en clair.
4. Désactive l'enregistrement des mots de passe dans ton navigateur, pour ne garder que Bitwarden.

### Bon à savoir

- **Si le serveur est éteint ou en veille**, les applis Bitwarden gardent une copie et tu peux **lire** tes mots de passe. Les nouveaux mots de passe se synchronisent au retour du serveur.
- **Fais une copie de secours de temps en temps** :
  1. Va dans **Outils > Exporter le coffre** et choisis le format **.json (chiffré)**.
  2. Range le fichier ailleurs que sur le serveur, par exemple sur une clé USB.
- **Validation en deux étapes** (conseillé) : va dans **Paramètres > Sécurité > Connexion en deux étapes > Application d'authentification**. Garde bien le **code de récupération** sur papier.
- Aucun e-mail n'est configuré : les fonctions « indice par e-mail » et « vérifier l'e-mail » ne marchent pas, et ce n'est pas grave.

---

## 6. Paperless : tes papiers

Factures, fiches de paie, contrats, courriers : Paperless lit le texte (même sur une photo), les classe et te permet de chercher dedans (« facture swisscom 2025 »).

### Première connexion

1. Ouvre `https://homelab.tail3c5dc9.ts.net:8011`.
2. Connecte-toi avec le compte affiché à la fin de l'installation. Si tu l'as perdu : `sudo cat /opt/homelab/apps/paperless/.env`.
3. Va dans ton profil (en haut à droite) et **change le mot de passe**, puis range-le dans Vaultwarden.

### Ajouter des documents

- **Depuis le PC** : glisse les fichiers (PDF, JPG, PNG) sur la page d'accueil de Paperless.
- **Depuis le téléphone** : l'appli **Paperless Mobile** (Android, gratuite) prend en photo et envoie. Adresse du serveur : celle du point 1.
- **En vrac** : tout ce qui est déposé dans `/srv/paperless/a-classer` sur le serveur est importé puis retiré du dossier.

### Classement automatique

1. Crée quelques **étiquettes** (Facture, Banque, Santé, Travail…) et **correspondants** (Swisscom, ta banque…).
2. Classe tes 10 à 20 premiers documents à la main.
3. Ensuite, Paperless apprend : les nouveaux documents arrivent déjà étiquetés (algorithme « Auto », le réglage par défaut).

La base de Paperless est dans la sauvegarde de chaque nuit. Les documents eux-mêmes (`/srv/paperless/documents`) iront sur le NAS.

---

## 7. Home Assistant : la domotique

### Première configuration

1. Ouvre `https://homelab.tail3c5dc9.ts.net:8124` et crée ton compte.
2. Indique ta maison sur la carte (pour la météo et le lever du soleil).
3. Home Assistant propose les appareils qu'il trouve : clique sur **Configurer** pour chacun.

### Ajouter des appareils

- **Paramètres > Appareils et services > Ajouter une intégration**, puis cherche la marque : Philips Hue, IKEA, TP-Link Tapo, Shelly, Sonos, Google Cast, ta TV…
- Les appareils **Zigbee** (capteurs, ampoules bon marché) demandent une petite clé USB Zigbee (Sonoff ZBDongle-E, ~25 CHF) branchée sur le serveur. Dis-moi si tu en achètes une : il faudra la donner au conteneur.

### Si un appareil n'est pas trouvé

Le pare-feu du serveur bloque le réseau de la maison (seul Tailscale passe). Certains appareils s'annoncent sur le réseau local. Autorise juste cette annonce :
```bash
sudo ufw allow in proto udp to any port 5353
```

### Appli téléphone

**Home Assistant** (Android, iPhone). Adresse : celle du point 1, avec Tailscale allumé.

---

## 8. Actual : ton budget

1. Ouvre `https://homelab.tail3c5dc9.ts.net:5007`.
2. Choisis un **mot de passe serveur** (range-le dans Vaultwarden).
3. **Create new file**, puis ajoute tes comptes (compte courant, épargne…) avec leur solde actuel.
4. Le principe des enveloppes : chaque franc reçu reçoit un rôle (loyer, courses, sorties, épargne…). Quand une enveloppe est vide, tu le vois tout de suite.
5. Importer ton historique : télécharge un relevé **CSV** ou **OFX** depuis l'e-banking, puis dans Actual, **Import** sur le compte.

Sur le téléphone, ouvre la même adresse dans le navigateur, puis **Ajouter à l'écran d'accueil**.

---

## 9. Speedtest Tracker : ta connexion internet

Le débit est mesuré automatiquement à chaque heure (à la minute 17).

1. Ouvre `https://homelab.tail3c5dc9.ts.net:8766` et connecte-toi avec le compte affiché à la fin de l'installation (`sudo cat /opt/homelab/apps/speedtest/.env`).
2. Change le mot de passe dans ton profil.
3. Le graphique montre le débit descendant, montant et le ping. Les trous sont les coupures. C'est la preuve à montrer à ton opérateur si la connexion ne tient pas ses promesses.

Le serveur est en Wi-Fi : le débit mesuré est celui du Wi-Fi, souvent plus bas que celui de la box. Le chiffre deviendra fiable avec un câble Ethernet.

---

## 10. Assistant de code dans VS Code (sur ton PC)

L'extension **Continue** utilise les modèles du serveur : discussion sur ton code, modifications, complétion automatique. Tout reste chez toi, et c'est gratuit.

1. Sur le tableau de bord > **Bureau des IA** > Télécharger un modèle : `qwen2.5-coder:1.5b-base` (1 Go, pour la complétion pendant que tu tapes).
2. Dans VS Code : **Extensions**, cherche **Continue**, puis **Installer**.
3. Clique sur l'icône Continue à gauche, puis sur l'engrenage (**Open configuration**).
4. Remplace tout le contenu par celui du fichier `apps/continue-config.yaml` de ce dépôt, et enregistre.
5. Tailscale doit être allumé sur le PC.

Utilisation :
- **Ctrl+L** : pose une question sur le fichier ouvert ou le code sélectionné.
- **Ctrl+I** : demande une modification (« ajoute la gestion des erreurs »), puis accepte ou refuse.
- La complétion s'affiche en gris pendant que tu tapes : **Tab** pour accepter.

La discussion utilise le même modèle qu'Anna : rien de plus en mémoire. Pendant qu'Anna parle ou réfléchit, l'assistant attend son tour, et l'inverse.

---

## 11. Ce qu'Anna sait faire en plus sur le serveur

- **« Comment va le serveur ? »** : températures, cartes graphiques, mémoire, disque, consommation, services en panne, sauvegarde.
- **« Redémarre Jellyfin »**, **« Arrête Immich »** : elle te demande d'accepter avant d'agir. Elle ne peut pas se redémarrer elle-même.
- **« Pourquoi Paperless ne marche pas ? »** : elle lit le journal du service et t'explique.
- **« Dessine-moi un chalet dans la neige, style aquarelle »** : l'image apparaît dans la conversation après 1 à 2 minutes. Pendant ce temps, son modèle est retiré des cartes graphiques pour laisser la place à ComfyUI, puis rechargé. Sa réponse suivante prend donc ~20 secondes de plus.

Ces outils se trouvent dans Réglages > Bureaux : « Serveur maison » et « Dessin (ComfyUI) ».

---

## 12. Coach Valorant

Après chaque partie (compétitive, non classée, Premier ou Swiftplay), Anna récupère les données officielles de Riot et t'envoie un rapport sur le téléphone :
- tes morts : où, à quel moment du round, échangées par un coéquipier ou pas, si tu étais isolé ;
- tes premiers sangs et tes premières morts ;
- l'économie : tes achats comparés à ceux de l'équipe ;
- tes points forts, tes 3 erreurs les plus coûteuses et un objectif pour la prochaine partie ;
- une carte avec tes morts (rouge) et tes kills (vert).

Tout s'affiche aussi sur la page **Coach Valorant** d'Anna (lien à gauche, ou `https://homelab.tail3c5dc9.ts.net:8443/valorant`).

### Réglages (une seule fois)

1. **Clé HenrikDev** (gratuite) : sur le Discord de HenrikDev, demande une clé « Basic ». Ensuite, dans Anna : **Réglages > Valorant**, colle la clé et ton Riot ID (`Pseudo#TAG`), puis choisis ta région (`eu`).
2. **Notifications** : la même appli **ntfy** que les alertes du serveur. Rien de plus à faire.
3. La 1re partie vue sert juste de point de départ. Les rapports arrivent à partir de la suivante, environ 5 minutes après la fin. Le bouton **Analyser ma dernière partie** fait un rapport tout de suite.

Tu peux aussi demander à Anna : « analyse ma dernière partie ».

### La vidéo de tes morts

Sur la page d'une partie, **Envoyer la vidéo** : le serveur découpe les 10 secondes avant chaque mort. Un modèle vision (`qwen2.5vl:7b`, téléchargé tout seul la 1re fois, ~6 Go) commente ta visée, ton placement et ton mouvement, puis Anna fait un bilan des habitudes qui reviennent. Tu reçois une notification quand c'est fini.

**Enregistrer avec OBS** (gratuit, recommandé) :
1. **Paramètres > Sortie > Enregistrement** : format **MKV** (une coupure ne perd pas le fichier), encodeur **NVIDIA NVENC H.264**, qualité **CQ 24**.
2. **Paramètres > Vidéo** : résolution de sortie **1280×720**, **30 images/s**. Une partie fait alors environ 1,5 Go.
3. **Garde le nom de fichier d'origine** (`2026-12-06 21-14-03.mkv`) : la date et l'heure servent à retrouver tes morts dans la vidéo. Les fichiers ShadowPlay (NVIDIA) marchent aussi.
4. Lance l'enregistrement avant le début de la partie et arrête-le à la fin.

**Si les clips ne montrent pas ta mort** (horloge du PC décalée) : ouvre « Régler le décalage », essaie +5 ou -10 secondes avec **Voir l'image** jusqu'à voir ta 1re mort, puis **Relancer avec ce décalage**.

Bon à savoir :
- **Pendant l'analyse de la vidéo** (quelques minutes), le modèle d'Anna sort des cartes graphiques. Sa réponse suivante prend ~20 secondes de plus.
- **Une seule vidéo est gardée sur le serveur** (la dernière envoyée). Les clips des morts restent.
- **Les commentaires sur la vidéo sont moins sûrs que le rapport :** un modèle vision juge mal un duel qui dure 200 ms. Le rapport, lui, se base sur les données exactes de Riot.
- **Tout se passe après la partie :** rien ne t'aide pendant que tu joues, ce qui reste dans les règles de Riot.

---

## 13. Minecraft Java : ton serveur de jeu

Un serveur Minecraft Java (Paper, plus fluide que le serveur officiel). C'est **la seule appli ouverte sur Internet** : tes amis peuvent y jouer sans Tailscale. Seuls les pseudos de la liste blanche entrent, avec un vrai compte Microsoft.

### Installer

En l'installant, tu acceptes le contrat de Minecraft (https://aka.ms/MinecraftEULA).

```bash
cd ~/serveur && git pull && sudo bash apps/install.sh minecraft
```

Le script demande ton pseudo : tu es mis sur la liste blanche et admin du serveur. Le premier démarrage prend 1 à 2 minutes (création du monde).

### Il dort quand personne ne joue

10 minutes après le départ du dernier joueur, Minecraft s'arrête et rend sa mémoire (tableau de bord : « en veille »). La première connexion le réveille : dans Minecraft, le serveur paraît hors ligne pendant environ une minute, puis clique sur **Actualiser** et rejoins normalement.

### Jouer depuis chez toi ou avec Tailscale

Dans Minecraft > Multijoueur > Ajouter un serveur, mets l'adresse `homelab` (avec Tailscale) ou l'adresse du serveur sur le réseau de la maison.

### Ouvrir aux amis (redirection de port sur ta box)

1. Va sur la page d'administration de ta box (souvent http://192.168.1.1), rubrique « Redirection de ports » ou « NAT/PAT ».
2. Ajoute une règle : port **25565**, protocole **TCP**, vers l'adresse du serveur sur le réseau de la maison (affichée par `hostname -I`, la première), port **25565**. **N'ouvre aucun autre port.**
3. Ton adresse publique est sur https://ifconfig.me : c'est elle que tes amis mettent dans Minecraft.

Bon à savoir :
- Tes amis voient ton adresse publique (comme pour tout serveur de jeu hébergé chez soi).
- Si l'adresse publique change (box redémarrée), redonne la nouvelle à tes amis.
- Si la redirection ne marche pas du tout, ton opérateur partage peut-être ton adresse entre plusieurs clients (« CGNAT ») : demande-lui une adresse IPv4 publique (souvent gratuit), ou fais jouer tes amis par Tailscale (Tailscale > Machines > homelab > Share).

### Ajouter ou retirer un ami

Dans le Terminal du tableau de bord :

```bash
sudo docker exec minecraft rcon-cli whitelist add PseudoDeTonAmi
```
```bash
sudo docker exec minecraft rcon-cli whitelist remove PseudoDeTonAmi
```

Le mettre admin (commandes, mode créatif) : `sudo docker exec minecraft rcon-cli op Pseudo`.

### Bon à savoir

- Le monde est dans la sauvegarde de 4 h (copié proprement même pendant une partie).
- Le serveur se met à jour (Paper et Minecraft) à chaque redémarrage : tableau de bord > Applications > Minecraft > **Redémarrer**. Tes amis doivent avoir la même version de Minecraft que le serveur.
- Il prend 4 Go de mémoire vive quand il tourne, rien quand il dort.

### Ouvrir ou fermer le port 25565

- **Fermer tout de suite** : tableau de bord > Applications > Minecraft > **Arrêter**. Le serveur s'arrête et le port se ferme (plus de réveil). **Démarrer** rouvre.
- **Fermer pour de bon à Internet** : supprime la redirection sur ta box. Les appareils de la maison et de Tailscale peuvent encore jouer.
- **Fermer aussi pour la maison** (pare-feu du serveur) : `sudo ufw delete allow 25565/tcp` ; rouvrir : `sudo ufw allow 25565/tcp`.

---

## 14. NAS : les disques durs du serveur

Les films, la musique, les photos d'Immich, les documents de Paperless et les sauvegardes passent du SSD sur des disques durs. Avec **2 disques de même taille**, ils sont en miroir : si un disque meurt, rien n'est perdu. Les applis ne voient aucune différence (mêmes dossiers, même WinSCP pour envoyer des films).

### Installer

1. Éteins le serveur, branche le ou les disques, rallume.
2. Liste les disques :
   ```bash
   cd ~/serveur && git pull && sudo bash nas/install.sh
   ```
3. Repère tes nouveaux disques par leur taille (par ex. `/dev/sda` et `/dev/sdb`), puis lance la commande en remplaçant les noms. **Ces disques sont effacés**, le script demande d'écrire `EFFACER` :
   ```bash
   sudo bash nas/install.sh /dev/sda /dev/sdb
   ```
   Les applis s'arrêtent le temps de copier tes fichiers sur le NAS, puis redémarrent.
4. Vérifie tes films (Jellyfin), photos (Immich) et documents (Paperless). Si tout est là, libère le SSD :
   ```bash
   sudo rm -rf /srv/.avant-nas
   ```

### Surveillance

- Chaque 1er du mois à 5 h, tous les fichiers sont relus ; avec 2 disques, une erreur est réparée avec la copie de l'autre disque.
- Les disques sont surveillés en continu (SMART). Un disque qui s'abîme, un NAS qui ne monte plus ou plein à 90 % : alerte sur ton téléphone.
- Après avoir remplacé un disque, efface l'alerte : `sudo rm /etc/homelab/alerte-disques`. Si un disque du miroir est mort, envoie-moi l'alerte avant de toucher à quoi que ce soit.

---

## 15. SSH par clé

SSH (et WinSCP) n'est plus ouvert au réseau de la maison, seulement par Tailscale, et n'accepte plus de mot de passe : seulement la clé de ton PC. En secours, le Terminal du tableau de bord marche toujours.

1. Sur ton PC Windows, ouvre **PowerShell** et crée ta clé (appuie sur Entrée à chaque question) :
   ```powershell
   ssh-keygen -t ed25519
   ```
2. Envoie-la au serveur (remplace `TON-COMPTE` par ton compte du serveur ; il demande ton mot de passe une dernière fois) :
   ```powershell
   type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh TON-COMPTE@homelab "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys"
   ```
3. Sur le serveur (Terminal du tableau de bord) :
   ```bash
   cd ~/serveur && git pull && sudo bash dashboard/ssh.sh
   ```
   Il doit dire « par clé seulement ».
4. Vérifie depuis PowerShell : `ssh TON-COMPTE@homelab` doit entrer **sans** demander de mot de passe.
5. **WinSCP** : Modifier le site > Avancé > SSH > Authentification > Fichier de clé privée : choisis `id_ed25519` dans `C:\Users\<toi>\.ssh` (WinSCP propose de le convertir : accepte).

Nouveau PC ou téléphone : refais les étapes 1 et 2 depuis un appareil déjà autorisé, ou ajoute la clé à la main dans `~/.ssh/authorized_keys` depuis le Terminal du tableau de bord.

---

## Si quelque chose ne marche pas

| Problème | Solution |
|---|---|
| La page ne s'ouvre pas | Vérifie que Tailscale est allumé et connecté sur l'appareil. |
| « Service indisponible » ou erreur 502 | Tableau de bord > Applications : l'appli est-elle en marche ? Sinon, clique sur **Démarrer**. |
| L'appli redémarre en boucle | Tableau de bord > Services > **Journal** de l'appli, puis envoie-moi une photo. |
| Plus d'internet sur les appareils | AdGuard : le serveur est éteint. Désactive « Override DNS servers » dans Tailscale. |
