#!/bin/sh
# One-time setup for the site's AI option ("Let AI sketch one for you").
#
# Run by the Firebase project's owner, in a terminal where Google's gcloud
# command is signed in as them (gcloud auth login), or in Google Cloud
# Shell, where it already is:
#
#     sh tools/setup_ai.sh
#
# What it does, in order. Each step is safe to run again.
#   1. checks the project is on the pay-as-you-go (Blaze) plan
#   2. turns on the Google services a Cloud Function needs
#   3. creates the small database that counts each day's use
#   4. asks for your Anthropic API key and stores it in Secret Manager
#      (typed hidden; it is never shown, saved in a file, or sent anywhere
#      but Google's Secret Manager)
#   5. lets the account GitHub publishes with also publish the function
#   6. lets the function read the key and the counter
#
# After it, the next publish from GitHub puts the AI option online.

PROJECT="${PROJECT:-c64-adventure-maker}"
SECRET="ANTHROPIC_API_KEY"
FAILED=0

say()  { printf '\n%s\n' "$1"; }
ok()   { printf '  ok      %s\n' "$1"; }
bad()  { printf '  FAILED  %s\n' "$1"; FAILED=1; }
quiet() { "$@" >/dev/null 2>&1; }

if ! command -v gcloud >/dev/null 2>&1; then
    echo "This needs Google's gcloud command. Install it (on a Mac:"
    echo "brew install --cask google-cloud-sdk), or run this in Google Cloud Shell:"
    echo "  https://console.cloud.google.com/?cloudshell=true"
    exit 1
fi

say "Project: $PROJECT"
if ! quiet gcloud projects describe "$PROJECT"; then
    echo "  You don't seem to be signed in as someone who can see $PROJECT."
    exit 1
fi
quiet gcloud config set project "$PROJECT"
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
RUNTIME="$NUMBER-compute@developer.gserviceaccount.com"

say "1. Pay-as-you-go plan"
BILLING=$(gcloud billing projects describe "$PROJECT" --format='value(billingEnabled)' 2>/dev/null)
if [ "$BILLING" = "True" ]; then
    ok "the project is on the Blaze plan"
else
    bad "the project is not on the Blaze plan yet"
    echo "          Upgrade it in the Firebase console (bottom left: Upgrade),"
    echo "          then run this again. Nothing else was changed."
    exit 1
fi

say "2. Google services"
for api in cloudfunctions cloudbuild artifactregistry run eventarc pubsub \
           storage secretmanager firestore firebaserules iam \
           cloudresourcemanager serviceusage; do
    if quiet gcloud services enable "$api.googleapis.com"; then
        ok "$api"
    else
        bad "$api could not be turned on"
    fi
done

say "3. The counter's database"
if quiet gcloud firestore databases describe --database='(default)'; then
    ok "already there"
elif quiet gcloud firestore databases create --location=nam5 --type=firestore-native; then
    ok "created"
else
    bad "the database could not be created"
fi

say "4. Your Anthropic API key"
KEEP=no
if quiet gcloud secrets versions describe latest --secret="$SECRET"; then
    printf '  A key is already stored. Replace it? [y/N] '
    read -r REPLY
    case "$REPLY" in y|Y|yes|YES) ;; *) KEEP=yes ;; esac
fi
if [ "$KEEP" = yes ]; then
    ok "kept the key that was already stored"
else
    echo "  Paste the key (it starts with sk-ant-) and press Enter."
    echo "  Nothing will appear as you paste: that is deliberate."
    printf '  Key: '
    stty -echo 2>/dev/null
    read -r KEY
    stty echo 2>/dev/null
    printf '\n'
    KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
    case "$KEY" in
        sk-ant-*)
            quiet gcloud secrets describe "$SECRET" ||
                quiet gcloud secrets create "$SECRET" --replication-policy=automatic
            if printf '%s' "$KEY" | quiet gcloud secrets versions add "$SECRET" --data-file=-; then
                ok "stored in Secret Manager as $SECRET"
            else
                bad "the key could not be stored"
            fi
            ;;
        *)
            bad "that doesn't look like an Anthropic key (it should start with sk-ant-); nothing was stored"
            ;;
    esac
    KEY=""
fi

say "5. Letting GitHub publish the function"
# The account whose key is in the repository's GitHub secret: the one (or
# ones) here that has a downloaded key.
FOUND=no
for account in $(gcloud iam service-accounts list --format='value(email)'); do
    KEYS=$(gcloud iam service-accounts keys list --iam-account="$account" \
               --managed-by=user --format='value(name)' 2>/dev/null)
    [ -n "$KEYS" ] || continue
    FOUND=yes
    GRANTED=yes
    for role in firebase.admin cloudfunctions.admin run.admin \
                iam.serviceAccountUser secretmanager.admin \
                artifactregistry.admin cloudbuild.builds.editor \
                serviceusage.serviceUsageAdmin firebaserules.admin; do
        quiet gcloud projects add-iam-policy-binding "$PROJECT" \
            --member="serviceAccount:$account" --role="roles/$role" \
            --condition=None || GRANTED=no
    done
    if [ "$GRANTED" = yes ]; then ok "$account"; else bad "$account could not be given every permission"; fi
done
[ "$FOUND" = yes ] || bad "no service account with a downloaded key was found"

say "6. Letting the function read the key and the counter"
if quiet gcloud iam service-accounts describe "$RUNTIME"; then
    if quiet gcloud secrets add-iam-policy-binding "$SECRET" \
        --member="serviceAccount:$RUNTIME" --role=roles/secretmanager.secretAccessor; then
        ok "the key"
    else
        bad "access to the key could not be given"
    fi
    GRANTED=yes
    for role in datastore.user cloudbuild.builds.builder logging.logWriter; do
        quiet gcloud projects add-iam-policy-binding "$PROJECT" \
            --member="serviceAccount:$RUNTIME" --role="roles/$role" \
            --condition=None || GRANTED=no
    done
    if [ "$GRANTED" = yes ]; then ok "the counter"; else bad "access to the counter could not be given"; fi
else
    ok "nothing to do yet (Google creates that account at the first publish)"
fi

if [ "$FAILED" = 0 ]; then
    say "All done. The next publish from GitHub puts the AI option online."
else
    say "Some steps failed (marked FAILED above). Copy this output to whoever is helping you."
    exit 1
fi
