# Vérification en deux étapes de Renblood

Le site prend en charge les codes TOTP d’une application d’authentification après la connexion Google. Le mode obligatoire peut couvrir tous les comptes, avant la création du personnage comme pour les joueurs existants.

Le [dossier de mise en production](production-mfa-2026-12-16.md) décrit les cibles vérifiées, la séquence de publication, la recette et le retour arrière.

## Réglages du backend

| Variable | Valeurs | Effet |
| --- | --- | --- |
| ACCOUNT_MFA_MODE | off, required | required impose un TOTP signé par Firebase sur les appels web authentifiés, quel que soit le rôle |
| ADMIN_MFA_MODE | off, optional, required | Permet un pilote administrateur puis l’obligation sur les opérations admin |
| FIREBASE_PROJECT_ID | Identifiant du projet cible | Production utilise renblood-website |
| FIREBASE_VERIFY_ONLY | true, absent ou false | true est strictement réservé au projet isolé de staging, jamais à la production |

Les valeurs par défaut des modes MFA sont off. En mode obligatoire pour tous, seul le POST de bootstrap /players/onboarding/session/ reste accessible avec une session Google seule pour récupérer la politique et afficher la page Sécurité. Les autorisations habituelles continuent à s’appliquer aux routes publiques et aux accès Minecraft.

## Parcours utilisateur

La page /account/security est accessible par le bouton bouclier près du profil sur ordinateur et par Sécurité du compte dans le menu mobile. Un compte non enrôlé est redirigé vers cette page quand la politique le requiert. Il confirme Google, scanne un QR code généré localement ou saisit la clé manuellement, puis valide son code à six chiffres. En mode obligatoire, il se reconnecte après l’association pour obtenir une session Firebase avec TOTP.

Un nouveau compte accomplit cette étape avant de créer sa fiche. Un compte déjà enrôlé reçoit le défi TOTP après Google. Le backend contrôle le deuxième facteur dans le jeton signé de la session, sans se fier à une case du profil ou à une simple liste de facteurs associés.

## Validation

Les tests ciblés sont utils.test_account_mfa, utils.test_admin_mfa et utils.test_admin_access côté backend, et npm run test:mfa côté front. La recette préproduction a été validée par l’utilisateur avec Yololaxe. Elle ne modifie aucun facteur de production.

Le compte ou téléphone perdu nécessite une récupération ciblée après vérification d’identité. Les codes et clés d’enrôlement restent privés. Désactiver l’obligation applicative ne retire pas le facteur Firebase déjà associé.

Le front de production se construit avec npm run build:prod. Le build renseigne dist/release.json avec sa révision Git. La configuration du projet Firebase isolé est exclusivement sélectionnable par un build staging explicite.
