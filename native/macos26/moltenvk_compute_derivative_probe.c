/* Execute a linear compute-derivative SPIR-V module through MoltenVK. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

#define VK_CHECK(call) do { \
    VkResult checked_result = (call); \
    if (checked_result != VK_SUCCESS) { \
        fprintf(stderr, "%s failed: %d\n", #call, checked_result); \
        result = 1; \
        goto cleanup; \
    } \
} while (0)

static int has_extension(VkPhysicalDevice device, const char *name)
{
    VkExtensionProperties *extensions = NULL;
    uint32_t count = 0;
    int found = 0;
    if (vkEnumerateDeviceExtensionProperties(device, NULL, &count, NULL) != VK_SUCCESS)
        return 0;
    extensions = calloc(count, sizeof(*extensions));
    if (!extensions)
        return 0;
    if (vkEnumerateDeviceExtensionProperties(device, NULL, &count, extensions) == VK_SUCCESS)
    {
        for (uint32_t i = 0; i < count; i++)
            found |= !strcmp(extensions[i].extensionName, name);
    }
    free(extensions);
    return found;
}

static uint32_t find_memory_type(VkPhysicalDevice physical_device, uint32_t allowed,
                                 VkMemoryPropertyFlags required)
{
    VkPhysicalDeviceMemoryProperties properties;
    vkGetPhysicalDeviceMemoryProperties(physical_device, &properties);
    for (uint32_t i = 0; i < properties.memoryTypeCount; i++)
    {
        if ((allowed & (1u << i)) &&
            (properties.memoryTypes[i].propertyFlags & required) == required)
            return i;
    }
    return UINT32_MAX;
}

static void *read_file(const char *path, size_t *size)
{
    FILE *file = fopen(path, "rb");
    void *data = NULL;
    long length;
    if (!file || fseek(file, 0, SEEK_END) || (length = ftell(file)) < 0 ||
        fseek(file, 0, SEEK_SET))
        goto done;
    data = malloc((size_t)length);
    if (!data || fread(data, 1, (size_t)length, file) != (size_t)length)
    {
        free(data);
        data = NULL;
        goto done;
    }
    *size = (size_t)length;
done:
    if (file)
        fclose(file);
    return data;
}

int main(int argc, char **argv)
{
    const char *device_extensions[2];
    uint32_t device_extension_count = 0;
    VkApplicationInfo app = {
        .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "moltenvk-compute-derivative-probe",
        .apiVersion = VK_API_VERSION_1_3,
    };
    VkInstanceCreateInfo instance_info = {
        .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
        .pApplicationInfo = &app,
    };
    VkPhysicalDeviceComputeShaderDerivativesFeaturesKHR derivative_features = {
        .sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_COMPUTE_SHADER_DERIVATIVES_FEATURES_KHR,
        .computeDerivativeGroupLinear = VK_TRUE,
    };
    VkInstance instance = VK_NULL_HANDLE;
    VkPhysicalDevice physical_device = VK_NULL_HANDLE;
    VkDevice device = VK_NULL_HANDLE;
    VkQueue queue = VK_NULL_HANDLE;
    VkBuffer buffer = VK_NULL_HANDLE;
    VkDeviceMemory memory = VK_NULL_HANDLE;
    VkDescriptorSetLayout descriptor_layout = VK_NULL_HANDLE;
    VkPipelineLayout pipeline_layout = VK_NULL_HANDLE;
    VkShaderModule shader = VK_NULL_HANDLE;
    VkPipeline pipeline = VK_NULL_HANDLE;
    VkDescriptorPool descriptor_pool = VK_NULL_HANDLE;
    VkCommandPool command_pool = VK_NULL_HANDLE;
    VkFence fence = VK_NULL_HANDLE;
    void *spirv = NULL;
    size_t spirv_size = 0;
    int result = 1;

    if (argc != 2)
    {
        fprintf(stderr, "usage: %s linear-derivative.spv\n", argv[0]);
        return 1;
    }
    spirv = read_file(argv[1], &spirv_size);
    if (!spirv || spirv_size % sizeof(uint32_t))
    {
        fprintf(stderr, "Unable to read valid SPIR-V: %s\n", argv[1]);
        goto cleanup;
    }

    VK_CHECK(vkCreateInstance(&instance_info, NULL, &instance));
    uint32_t physical_count = 1;
    VK_CHECK(vkEnumeratePhysicalDevices(instance, &physical_count, &physical_device));
    if (!physical_count)
    {
        fprintf(stderr, "No Vulkan physical device\n");
        goto cleanup;
    }
    if (!has_extension(physical_device, VK_KHR_COMPUTE_SHADER_DERIVATIVES_EXTENSION_NAME))
    {
        fprintf(stderr, "VK_KHR_compute_shader_derivatives is not advertised\n");
        goto cleanup;
    }
    device_extensions[device_extension_count++] =
        VK_KHR_COMPUTE_SHADER_DERIVATIVES_EXTENSION_NAME;
    if (has_extension(physical_device, "VK_KHR_portability_subset"))
        device_extensions[device_extension_count++] = "VK_KHR_portability_subset";

    uint32_t queue_count = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(physical_device, &queue_count, NULL);
    VkQueueFamilyProperties *queue_properties = calloc(queue_count, sizeof(*queue_properties));
    if (!queue_properties)
        goto cleanup;
    vkGetPhysicalDeviceQueueFamilyProperties(physical_device, &queue_count, queue_properties);
    uint32_t queue_family = UINT32_MAX;
    for (uint32_t i = 0; i < queue_count; i++)
    {
        if (queue_properties[i].queueFlags & VK_QUEUE_COMPUTE_BIT)
        {
            queue_family = i;
            break;
        }
    }
    free(queue_properties);
    if (queue_family == UINT32_MAX)
    {
        fprintf(stderr, "No compute queue family\n");
        goto cleanup;
    }

    float queue_priority = 1.0f;
    VkDeviceQueueCreateInfo queue_info = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex = queue_family,
        .queueCount = 1,
        .pQueuePriorities = &queue_priority,
    };
    VkDeviceCreateInfo device_info = {
        .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .pNext = &derivative_features,
        .queueCreateInfoCount = 1,
        .pQueueCreateInfos = &queue_info,
        .enabledExtensionCount = device_extension_count,
        .ppEnabledExtensionNames = device_extensions,
    };
    VK_CHECK(vkCreateDevice(physical_device, &device_info, NULL, &device));
    vkGetDeviceQueue(device, queue_family, 0, &queue);

    VkBufferCreateInfo buffer_info = {
        .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
        .size = 4 * 4 * sizeof(float),
        .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
    };
    VK_CHECK(vkCreateBuffer(device, &buffer_info, NULL, &buffer));
    VkMemoryRequirements memory_requirements;
    vkGetBufferMemoryRequirements(device, buffer, &memory_requirements);
    uint32_t memory_type = find_memory_type(
        physical_device, memory_requirements.memoryTypeBits,
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
    if (memory_type == UINT32_MAX)
    {
        fprintf(stderr, "No coherent host-visible memory type\n");
        goto cleanup;
    }
    VkMemoryAllocateInfo allocation_info = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = memory_requirements.size,
        .memoryTypeIndex = memory_type,
    };
    VK_CHECK(vkAllocateMemory(device, &allocation_info, NULL, &memory));
    VK_CHECK(vkBindBufferMemory(device, buffer, memory, 0));

    VkDescriptorSetLayoutBinding descriptor_binding = {
        .binding = 0,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .descriptorCount = 1,
        .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT,
    };
    VkDescriptorSetLayoutCreateInfo descriptor_layout_info = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = 1,
        .pBindings = &descriptor_binding,
    };
    VK_CHECK(vkCreateDescriptorSetLayout(device, &descriptor_layout_info, NULL,
                                         &descriptor_layout));
    VkPipelineLayoutCreateInfo pipeline_layout_info = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1,
        .pSetLayouts = &descriptor_layout,
    };
    VK_CHECK(vkCreatePipelineLayout(device, &pipeline_layout_info, NULL, &pipeline_layout));
    VkShaderModuleCreateInfo shader_info = {
        .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = spirv_size,
        .pCode = spirv,
    };
    VK_CHECK(vkCreateShaderModule(device, &shader_info, NULL, &shader));
    VkPipelineShaderStageCreateInfo stage_info = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
        .stage = VK_SHADER_STAGE_COMPUTE_BIT,
        .module = shader,
        .pName = "main",
    };
    VkComputePipelineCreateInfo pipeline_info = {
        .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = stage_info,
        .layout = pipeline_layout,
    };
    VK_CHECK(vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &pipeline_info, NULL, &pipeline));

    VkDescriptorPoolSize pool_size = {
        .type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .descriptorCount = 1,
    };
    VkDescriptorPoolCreateInfo pool_info = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1,
        .poolSizeCount = 1,
        .pPoolSizes = &pool_size,
    };
    VK_CHECK(vkCreateDescriptorPool(device, &pool_info, NULL, &descriptor_pool));
    VkDescriptorSetAllocateInfo set_info = {
        .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = descriptor_pool,
        .descriptorSetCount = 1,
        .pSetLayouts = &descriptor_layout,
    };
    VkDescriptorSet descriptor_set;
    VK_CHECK(vkAllocateDescriptorSets(device, &set_info, &descriptor_set));
    VkDescriptorBufferInfo descriptor_buffer = {
        .buffer = buffer,
        .offset = 0,
        .range = VK_WHOLE_SIZE,
    };
    VkWriteDescriptorSet write = {
        .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
        .dstSet = descriptor_set,
        .dstBinding = 0,
        .descriptorCount = 1,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
        .pBufferInfo = &descriptor_buffer,
    };
    vkUpdateDescriptorSets(device, 1, &write, 0, NULL);

    VkCommandPoolCreateInfo command_pool_info = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
        .queueFamilyIndex = queue_family,
    };
    VK_CHECK(vkCreateCommandPool(device, &command_pool_info, NULL, &command_pool));
    VkCommandBufferAllocateInfo command_info = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = command_pool,
        .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
        .commandBufferCount = 1,
    };
    VkCommandBuffer command_buffer;
    VK_CHECK(vkAllocateCommandBuffers(device, &command_info, &command_buffer));
    VkCommandBufferBeginInfo begin_info = {
        .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
    };
    VK_CHECK(vkBeginCommandBuffer(command_buffer, &begin_info));
    vkCmdBindPipeline(command_buffer, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(command_buffer, VK_PIPELINE_BIND_POINT_COMPUTE,
                            pipeline_layout, 0, 1, &descriptor_set, 0, NULL);
    vkCmdDispatch(command_buffer, 1, 1, 1);
    VK_CHECK(vkEndCommandBuffer(command_buffer));
    VkSubmitInfo submit_info = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
        .commandBufferCount = 1,
        .pCommandBuffers = &command_buffer,
    };
    VkFenceCreateInfo fence_info = { .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO };
    VK_CHECK(vkCreateFence(device, &fence_info, NULL, &fence));
    VK_CHECK(vkQueueSubmit(queue, 1, &submit_info, fence));
    VK_CHECK(vkWaitForFences(device, 1, &fence, VK_TRUE, UINT64_MAX));

    float *values;
    VK_CHECK(vkMapMemory(device, memory, 0, VK_WHOLE_SIZE, 0, (void **)&values));
    result = 0;
    for (uint32_t lane = 0; lane < 4; lane++)
        result |= values[lane * 4] != 1.0f || values[lane * 4 + 1] != 2.0f ||
                  values[lane * 4 + 2] != 3.0f;
    vkUnmapMemory(device, memory);
    printf("vulkan_linear_dfdx: %s\n", result ? "fail" : "pass");
    printf("vulkan_linear_dfdy: %s\n", result ? "fail" : "pass");
    printf("vulkan_linear_fwidth: %s\n", result ? "fail" : "pass");
    if (result)
        result = 2;

cleanup:
    if (device)
        vkDeviceWaitIdle(device);
    if (fence)
        vkDestroyFence(device, fence, NULL);
    if (command_pool)
        vkDestroyCommandPool(device, command_pool, NULL);
    if (descriptor_pool)
        vkDestroyDescriptorPool(device, descriptor_pool, NULL);
    if (pipeline)
        vkDestroyPipeline(device, pipeline, NULL);
    if (shader)
        vkDestroyShaderModule(device, shader, NULL);
    if (pipeline_layout)
        vkDestroyPipelineLayout(device, pipeline_layout, NULL);
    if (descriptor_layout)
        vkDestroyDescriptorSetLayout(device, descriptor_layout, NULL);
    if (buffer)
        vkDestroyBuffer(device, buffer, NULL);
    if (memory)
        vkFreeMemory(device, memory, NULL);
    if (device)
        vkDestroyDevice(device, NULL);
    if (instance)
        vkDestroyInstance(instance, NULL);
    free(spirv);
    return result;
}
