#
# SPDX-License-Identifier: Apache-2.0
#

# Enable virtual A/B OTA
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota/launch_with_vendor_ramdisk.mk)

# Enable project quotas and casefolding for emulated storage without sdcardfs
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)

# API
PRODUCT_SHIPPING_API_LEVEL := 31

# ART: not in recovery. The default needs a kernel to look at, which isn't here
PRODUCT_ENABLE_UFFD_GC := false

# Boot control
PRODUCT_PACKAGES += \
    android.hardware.boot-service.qti.redwood.recovery

# OTA: this tree makes no OTA package, and has no kernel to put into one
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS := false

# Partitions
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# Prebuilts: the blobs are 4K aligned
PRODUCT_CHECK_PREBUILT_MAX_PAGE_SIZE := false

# Soong namespaces
PRODUCT_SOONG_NAMESPACES += \
    $(LOCAL_PATH)

# Update engine
PRODUCT_PACKAGES += \
    update_engine_sideload
