/* Report the exact Vulkan capability conjunction VKD3D-Proton uses for SM 6.6. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static int has_extension(VkPhysicalDevice device, const char *name)
{
    VkExtensionProperties *extensions;
    uint32_t count = 0;
    uint32_t i;

    if (vkEnumerateDeviceExtensionProperties(device, NULL, &count, NULL) != VK_SUCCESS)
        return 0;
    extensions = calloc(count, sizeof(*extensions));
    if (!extensions)
        return 0;
    if (vkEnumerateDeviceExtensionProperties(device, NULL, &count, extensions) != VK_SUCCESS)
    {
        free(extensions);
        return 0;
    }
    for (i = 0; i < count; i++)
    {
        if (!strcmp(extensions[i].extensionName, name))
        {
            free(extensions);
            return 1;
        }
    }
    free(extensions);
    return 0;
}

int main(void)
{
    VkApplicationInfo app = {
        .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "uefn-sm66-capability-probe",
        .apiVersion = VK_API_VERSION_1_3,
    };
    VkInstanceCreateInfo create_info = {
        .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app,
    };
    VkPhysicalDeviceComputeShaderDerivativesFeaturesKHR derivatives = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_COMPUTE_SHADER_DERIVATIVES_FEATURES_KHR,
    };
    VkPhysicalDeviceVulkan13Features features13 = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES,
    };
    VkPhysicalDeviceVulkan12Features features12 = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES,
        .pNext = &features13,
    };
    VkPhysicalDeviceFeatures2 features2 = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2,
        .pNext = &features12,
    };
    VkPhysicalDeviceVulkan13Properties properties13 = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_PROPERTIES,
    };
    VkPhysicalDeviceProperties2 properties2 = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,
        .pNext = &properties13,
    };
    VkPhysicalDeviceProperties properties;
    VkPhysicalDevice device;
    VkInstance instance;
    VkResult result;
    uint32_t count = 0;
    int compute_derivatives;
    int fixed_subgroup_size;
    int compute_required_size;
    int subgroup_gate;
    int sm66_gate;

    result = vkCreateInstance(&create_info, NULL, &instance);
    if (result != VK_SUCCESS)
    {
        fprintf(stderr, "vkCreateInstance failed: %d\n", result);
        return 1;
    }
    result = vkEnumeratePhysicalDevices(instance, &count, NULL);
    if (result != VK_SUCCESS || !count)
    {
        fprintf(stderr, "vkEnumeratePhysicalDevices failed: %d count=%u\n", result, count);
        vkDestroyInstance(instance, NULL);
        return 1;
    }
    count = 1;
    result = vkEnumeratePhysicalDevices(instance, &count, &device);
    if (result != VK_SUCCESS && result != VK_INCOMPLETE)
    {
        fprintf(stderr, "vkEnumeratePhysicalDevices(device) failed: %d\n", result);
        vkDestroyInstance(instance, NULL);
        return 1;
    }

    compute_derivatives = has_extension(
        device, VK_KHR_COMPUTE_SHADER_DERIVATIVES_EXTENSION_NAME);
    if (compute_derivatives)
        features13.pNext = &derivatives;

    vkGetPhysicalDeviceProperties(device, &properties);
    vkGetPhysicalDeviceFeatures2(device, &features2);
    vkGetPhysicalDeviceProperties2(device, &properties2);

    fixed_subgroup_size = properties13.minSubgroupSize == properties13.maxSubgroupSize;
    compute_required_size =
        (properties13.requiredSubgroupSizeStages & VK_SHADER_STAGE_COMPUTE_BIT) != 0;
    subgroup_gate = fixed_subgroup_size || compute_required_size;
    sm66_gate = derivatives.computeDerivativeGroupLinear &&
        features12.shaderBufferInt64Atomics &&
        features12.shaderInt8 && subgroup_gate;

    printf("device: %s\n", properties.deviceName);
    printf("compute_derivative_group_linear: %s\n",
           derivatives.computeDerivativeGroupLinear ? "pass" : "fail");
    printf("shader_buffer_int64_atomics: %s\n",
           features12.shaderBufferInt64Atomics ? "pass" : "fail");
    printf("shader_int8: %s\n", features12.shaderInt8 ? "pass" : "fail");
    printf("subgroup_size_control: %s\n",
           features13.subgroupSizeControl ? "pass" : "fail");
    printf("compute_full_subgroups: %s\n",
           features13.computeFullSubgroups ? "pass" : "fail");
    printf("subgroup_range: %u..%u\n",
           properties13.minSubgroupSize, properties13.maxSubgroupSize);
    printf("required_subgroup_size_compute: %s\n",
           compute_required_size ? "pass" : "fail");
    printf("vkd3d_subgroup_predicate: %s\n", subgroup_gate ? "pass" : "fail");
    printf("vkd3d_sm66_predicate: %s\n", sm66_gate ? "pass" : "fail");

    vkDestroyInstance(instance, NULL);
    return sm66_gate ? 0 : 2;
}
