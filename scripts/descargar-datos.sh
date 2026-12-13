#!/usr/bin/env bash
set -euo pipefail

# Descarga y prepara el dataset asignado en datos/entrada/ y genera datos/dataset.env
# Uso: ./scripts/descargar-datos.sh <dataset>
# Datasets soportados: imagenette, imagewoof, caltech101, flowers102, pets, stanforddogs, coco, div2k

DATASET="${1:-stanforddogs}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${ROOT_DIR}/datos"
IN_DIR="${DATA_DIR}/entrada"
OUT_DIR="${DATA_DIR}/salida"

mkdir -p "${IN_DIR}" "${OUT_DIR}"

write_env() {
  local subdir="$1"
  local max_imgs="$2"
  cat > "${DATA_DIR}/dataset.env" <<EOF
DATASET=${DATASET}
INPUT_SUBDIR=${subdir}
MAX_IMAGES=${max_imgs}
EOF
  echo "[descargar-datos] Configuracion guardada en ${DATA_DIR}/dataset.env:"
  cat "${DATA_DIR}/dataset.env"
}

case "${DATASET}" in
  stanforddogs)
    # Equipo 6: Stanford Dogs (5,000 de 20,580 fotos)
    TARGET_DIR="${IN_DIR}/images/Images"
    if [ -d "${TARGET_DIR}" ] && [ "$(find "${TARGET_DIR}" -type f -iname '*.jpg' | head -n 10 | wc -l)" -ge 10 ]; then
      echo "[descargar-datos] Stanford Dogs ya disponible en ${TARGET_DIR}"
    else
      TMP_TAR="${DATA_DIR}/images.tar"
      echo "[descargar-datos] Descargando Stanford Dogs (778 MiB)..."
      curl -fSL "http://vision.stanford.edu/aditya86/ImageNetDogs/images.tar" -o "${TMP_TAR}"
      mkdir -p "${IN_DIR}/images"
      tar -xf "${TMP_TAR}" -C "${IN_DIR}/images"
      rm -f "${TMP_TAR}"
    fi
    write_env "images/Images" 5000
    ;;
  imagenette)
    if [ ! -d "${IN_DIR}/imagenette2/val" ]; then
      curl -fSL "https://s3.amazonaws.com/fast-ai-imageclas/imagenette2.tgz" -o "${DATA_DIR}/imagenette2.tgz"
      tar -xzf "${DATA_DIR}/imagenette2.tgz" -C "${IN_DIR}"
      rm -f "${DATA_DIR}/imagenette2.tgz"
    fi
    write_env "imagenette2/val" 3925
    ;;
  imagewoof)
    if [ ! -d "${IN_DIR}/imagewoof2/val" ]; then
      curl -fSL "https://s3.amazonaws.com/fast-ai-imageclas/imagewoof2.tgz" -o "${DATA_DIR}/imagewoof2.tgz"
      tar -xzf "${DATA_DIR}/imagewoof2.tgz" -C "${IN_DIR}"
      rm -f "${DATA_DIR}/imagewoof2.tgz"
    fi
    write_env "imagewoof2/val" 3929
    ;;
  caltech101)
    if [ ! -d "${IN_DIR}/101_ObjectCategories" ]; then
      curl -fSL "https://data.caltech.edu/records/mzrjq-6wc02/files/caltech-101.zip" -o "${DATA_DIR}/caltech-101.zip"
      unzip -q "${DATA_DIR}/caltech-101.zip" -d "${DATA_DIR}/tmp_caltech"
      tar -xzf "${DATA_DIR}/tmp_caltech/caltech-101/101_ObjectCategories.tar.gz" -C "${IN_DIR}"
      rm -rf "${DATA_DIR}/caltech-101.zip" "${DATA_DIR}/tmp_caltech"
    fi
    write_env "101_ObjectCategories" 9000
    ;;
  flowers102)
    if [ ! -d "${IN_DIR}/jpg" ]; then
      curl -fSL "https://www.robots.ox.ac.uk/~vgg/data/flowers/102/102flowers.tgz" -o "${DATA_DIR}/102flowers.tgz"
      tar -xzf "${DATA_DIR}/102flowers.tgz" -C "${IN_DIR}"
      rm -f "${DATA_DIR}/102flowers.tgz"
    fi
    write_env "jpg" 8189
    ;;
  pets)
    if [ ! -d "${IN_DIR}/images" ]; then
      curl -fSL "https://www.robots.ox.ac.uk/~vgg/data/pets/data/images.tar.gz" -o "${DATA_DIR}/pets_images.tar.gz"
      tar -xzf "${DATA_DIR}/pets_images.tar.gz" -C "${IN_DIR}"
      rm -f "${DATA_DIR}/pets_images.tar.gz"
    fi
    write_env "images" 7349
    ;;
  coco)
    if [ ! -d "${IN_DIR}/val2017" ]; then
      curl -fSL "http://images.cocodataset.org/zips/val2017.zip" -o "${DATA_DIR}/val2017.zip"
      unzip -q "${DATA_DIR}/val2017.zip" -d "${IN_DIR}"
      rm -f "${DATA_DIR}/val2017.zip"
    fi
    write_env "val2017" 5000
    ;;
  div2k)
    if [ ! -d "${IN_DIR}/DIV2K_valid_HR" ]; then
      curl -fSL "http://data.vision.ee.ethz.ch/cvl/DIV2K/DIV2K_valid_HR.zip" -o "${DATA_DIR}/DIV2K_valid_HR.zip"
      unzip -q "${DATA_DIR}/DIV2K_valid_HR.zip" -d "${IN_DIR}"
      rm -f "${DATA_DIR}/DIV2K_valid_HR.zip"
    fi
    write_env "DIV2K_valid_HR" 100
    ;;
  *)
    echo "Dataset desconocido: ${DATASET}" >&2
    exit 1
    ;;
esac

TOTAL_FOUND=$(find "${IN_DIR}" -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' \) | wc -l | tr -d ' ')
echo "[descargar-datos] Total de imagenes disponibles en ${IN_DIR}: ${TOTAL_FOUND}"
